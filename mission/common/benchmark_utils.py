from contextlib import nullcontext

import torch
from torchvision.models import ResNet50_Weights, resnet50


RESNET50_WEIGHTS = ResNet50_Weights.IMAGENET1K_V1
INPUT_SHAPE = (3, 224, 224)
BATCH_SIZES = (1, 8)
WARMUP_STEPS = 20
TIMED_STEPS = 100


def require_cuda():
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA를 사용할 수 없습니다. 가상환경과 NVIDIA 드라이버를 확인하세요.")


def load_fp32_resnet50(*, use_channels_last=False):
    require_cuda()
    model = resnet50(weights=RESNET50_WEIGHTS)
    print("ResNet-50 불러오기 완료")
    model = model.to("cuda").eval()
    if use_channels_last:
        # 합성곱 가중치와 입력을 같은 메모리 형식으로 맞춥니다.
        model = model.to(memory_format=torch.channels_last)
    return model


def print_model_info(model):
    weight = next(model.parameters())
    print("GPU 이름:", torch.cuda.get_device_name(weight.device))
    print("모델 위치:", weight.device)
    print("가중치 자료형:", weight.dtype)


def run_benchmark(model, *, use_fp16_amp=False, use_channels_last=False):
    # AMP를 쓰는 실험은 예열과 시간·메모리 측정에 동일한 정밀도 설정을 적용합니다.
    precision = torch.autocast("cuda", dtype=torch.float16) if use_fp16_amp else nullcontext()
    with torch.inference_mode(), precision:
        for batch_size in BATCH_SIZES:
            # 입력 생성과 메모리 형식 변환을 먼저 끝내 순전파만 측정합니다.
            images = torch.randn(batch_size, *INPUT_SHAPE, device="cuda")
            if use_channels_last:
                images = images.contiguous(memory_format=torch.channels_last)

            # 초기 실행 비용을 제외하고, GPU의 예열 작업이 끝난 뒤 시간을 잽니다.
            for _ in range(WARMUP_STEPS):
                model(images)
            torch.cuda.synchronize()

            start = torch.cuda.Event(enable_timing=True)
            end = torch.cuda.Event(enable_timing=True)
            start.record()
            for _ in range(TIMED_STEPS):
                model(images)
            end.record()
            # CUDA 연산은 비동기이므로 종료 이벤트가 기록된 뒤 경과 시간을 읽습니다.
            end.synchronize()

            batch_ms = start.elapsed_time(end) / TIMED_STEPS
            images_per_sec = batch_size * 1000 / batch_ms
            print(
                f"배치 {batch_size} | 평균 {batch_ms:.3f} ms/배치"
                f" | 처리량 {images_per_sec:.1f} 장/초"
            )

            # 예열과 시간 측정의 이전 피크를 제외하고 추가 순전파 1회의 최대 할당량을 잽니다.
            # 이때 이미 할당된 모델과 입력도 최대 할당량에 포함됩니다.
            torch.cuda.reset_peak_memory_stats()
            model(images)
            torch.cuda.synchronize()
            peak_mib = torch.cuda.max_memory_allocated() / (1024 ** 2)
            print(f"배치 {batch_size} | 최대 GPU 메모리 {peak_mib:.1f} MiB")
