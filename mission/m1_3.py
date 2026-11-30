import torch

from torchvision.models import resnet50, ResNet50_Weights

# ImageNet으로 사전학습된 ResNet-50을 불러오기
model = resnet50(weights=ResNet50_Weights.IMAGENET1K_V1)

print("ResNet-50 불러오기 완료")

# 모델을 GPU로 옮기고 추론 모드로 설정합니다.
model = model.to("cuda")
model.eval()
model = model.to(memory_format=torch.channels_last)  # 추가: 모델의 가중치 배치 변경

# GPU 이름과 모델 가중치의 장치·자료형을 확인합니다.
weight = next(model.parameters())
print("GPU 이름:", torch.cuda.get_device_name())
print("모델 위치:", weight.device)
print("가중치 자료형:", weight.dtype)

# 배치 크기별로 예열한 뒤, 100회 추론의 평균 시간을 측정합니다.
warmup = 20
repeats = 100

with torch.inference_mode():
    for batch_size in (1, 8):
        # 입력을 미리 GPU에 만들어 추론 시간만 측정합니다.
        x = torch.randn(batch_size, 3, 224, 224, device="cuda")
        x = x.contiguous(memory_format=torch.channels_last)  # 추가: 입력의 메모리 배치 변경

        # 초기 실행에 드는 준비 시간이 측정에 섞이지 않도록 예열합니다.
        for _ in range(warmup):
            model(x)
        torch.cuda.synchronize()

        # GPU에서 추론을 시작하고 끝낸 시점을 기록합니다.
        start = torch.cuda.Event(enable_timing=True)
        end = torch.cuda.Event(enable_timing=True)

        start.record()
        for _ in range(repeats):
            model(x)
        end.record()
        end.synchronize()

        # 총 시간을 반복 횟수로 나누면 배치 1회당 평균 시간입니다.
        batch_ms = start.elapsed_time(end) / repeats
        images_per_sec = batch_size * 1000 / batch_ms

        print(f"배치 {batch_size} | 평균 {batch_ms:.3f} ms/배치 | 처리량 {images_per_sec:.1f} 장/초")

        # 공간 측정: 현재 배치로 추론할 때의 최대 GPU 메모리를 측정합니다.
        torch.cuda.reset_peak_memory_stats()
        model(x)
        torch.cuda.synchronize()

        peak_mib = torch.cuda.max_memory_allocated() / (1024 ** 2)
        print(f"배치 {batch_size} | 최대 GPU 메모리 {peak_mib:.1f} MiB")