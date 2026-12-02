import torch
from torch.ao.quantization import MinMaxObserver, QConfig, convert, prepare
from torchvision.models.quantization import resnet50

from common.benchmark_utils import INPUT_SHAPE, RESNET50_WEIGHTS, require_cuda, run_benchmark


def build_int8_resnet50():
    # 양자화할 수 있는 ResNet-50에 m1_1과 같은 ImageNet V1 가중치를 불러옵니다.
    model = resnet50(weights=RESNET50_WEIGHTS, quantize=False).eval()

    # 합성곱과 배치 정규화를 합치고, 가능한 곳에서는 ReLU도 묶어
    # 양자화된 합성곱 모듈로 변환할 수 있게 준비합니다.
    model.fuse_model()
    model = model.to("cuda")

    # 가중치와 활성화에 부호 있는 INT8을 사용합니다.
    # 대칭 양자화는 실수 0을 정수 0에 대응시킵니다.
    int8_observer = MinMaxObserver.with_args(
        dtype=torch.qint8,
        qscheme=torch.per_tensor_symmetric,
    )
    model.qconfig = QConfig(activation=int8_observer, weight=int8_observer)

    # 관찰기를 붙여서 보정 중 활성화의 최솟값과 최댓값을 수집할 수 있게 합니다.
    prepare(model, inplace=True)

    # 재실행할 때 같은 임의 입력으로 보정하도록 난수 시드를 고정합니다.
    generator = torch.Generator(device="cuda").manual_seed(0)
    with torch.no_grad():
        for _ in range(4):
            calibration_input = torch.randn(
                8, *INPUT_SHAPE, device="cuda", generator=generator
            )
            # 모델을 한 번 통과할 때마다 관찰기가 양자화에 쓸 값의 범위를 갱신합니다.
            model(calibration_input)

    # 보정 입력이 이후 GPU 메모리 측정에 포함되지 않도록 참조를 해제합니다.
    del calibration_input

    # 보정한 범위를 바탕으로 양자화 스케일을 정하고 INT8 모듈로 변환합니다.
    # 보정과 변환을 먼저 끝내야 아래 벤치마크에서 반복 추론 시간만 잴 수 있습니다.
    convert(model, inplace=True)
    return model


def main():
    require_cuda()
    model = build_int8_resnet50()
    # 측정 로그에서 실행 장치와 양자화 적용 여부를 확인할 수 있게 출력합니다.
    print("GPU 이름:", torch.cuda.get_device_name())
    print("입력 양자화 자료형:", model.quant.dtype)
    print("첫 번째 합성곱:", type(model.conv1).__name__)
    print("마지막 분류층:", type(model.fc).__name__)
    run_benchmark(model)


if __name__ == "__main__":
    main()
