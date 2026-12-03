from unittest.mock import patch
import torch
from benchmarks import m1_5
from common.accuracy_utils import load_validation, _validation_batches, evaluate_model_top1
from torch.ao.quantization import MinMaxObserver, QConfig

prepare = m1_5.prepare
def prepare_candidate(model, **kwargs):
    # 첫 번째 융합층의 출력 관찰기만 변경하고 가중치 관찰기는 재사용합니다.
    model.conv1.qconfig = QConfig(
        activation=MinMaxObserver.with_args(dtype=torch.quint8, qscheme=torch.per_tensor_affine),
        weight=model.qconfig.weight,
    )
    prepare(model, **kwargs)

with torch.inference_mode():
    print(torch.cuda.get_device_name(), torch.__version__)
    baseline = m1_5.build_int8_resnet50()
    with patch.object(m1_5, 'prepare', prepare_candidate):
        candidate = m1_5.build_int8_resnet50()
    dataset = load_validation()
    assert len(dataset) == 3925
    images, _ = next(_validation_batches(dataset, 'cuda', 8))
    base_out = baseline.conv1(baseline.quant(images))
    changed = candidate.conv1(candidate.quant(images))
    print('baseline conv1', base_out.dtype, base_out.q_scale())
    print('candidate conv1', changed.dtype, changed.q_scale(), changed.q_zero_point())
    # 실제 quint8 CUDA 텐서를 만들어 다음 연산이 해당 자료형을 받는지 직접 검사합니다.
    # 이 경로의 값은 호환성 확인용으로만 사용합니다.
    probe = torch.quantize_per_tensor(base_out.dequantize(), candidate.conv1.scale, 0, torch.quint8)
    print('probe', probe.dtype, probe.device)
    layer = 'maxpool'
    try:
        pooled = candidate.maxpool(probe)
        torch.cuda.synchronize()
        print('maxpool output', pooled.dtype)
        layer = 'layer1[0].conv1'
        candidate.layer1[0].conv1(pooled)
        torch.cuda.synchronize()
        print('next convolution passed')
    except RuntimeError as exc:
        print('failed at', layer, str(exc).splitlines()[0])
    if changed.dtype == torch.quint8:
        candidate(images)
        for name, model in [('baseline',baseline),('candidate',candidate)]:
            # 양자화된 모듈의 가중치는 packed 상태라 장치를 명시합니다.
            correct=total=0
            for batch, targets in _validation_batches(dataset,'cuda',8):
                correct+=(model(batch).argmax(1)==targets).sum().item()
                total+=len(targets)
            print(name,correct,total)
