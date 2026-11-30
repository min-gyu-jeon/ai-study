import torch
from torchvision.models import resnet50, ResNet50_Weights

# ImageNet으로 사전학습된 ResNet-50을 불러옵니다.
model = resnet50(weights=ResNet50_Weights.IMAGENET1K_V1)
print("ResNet-50 불러오기 완료")

# 모델을 GPU로 옮기고 평가 모드로 전환합니다.
model = model.to("cuda")
model.eval()

# m1.py, m3_channels_last.py와 동일하게 실제 모델 정보를 출력합니다.
weight = next(model.parameters())
print("GPU 이름:", torch.cuda.get_device_name(weight.device))
print("모델 위치:", weight.device)
print("가중치 자료형:", weight.dtype)

warmup = 20
repeats = 100

# FP16 혼합 정밀도를 적용합니다.
with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
    for batch_size in (1, 8):
        x = torch.randn(batch_size, 3, 224, 224, device="cuda")

        # 20회 예열합니다.
        for _ in range(warmup):
            model(x)
        torch.cuda.synchronize()

        # 시간 측정: 100회 추론의 평균 시간과 초당 처리량을 구합니다.
        start = torch.cuda.Event(enable_timing=True)
        end = torch.cuda.Event(enable_timing=True)

        start.record()
        for _ in range(repeats):
            model(x)
        end.record()
        end.synchronize()

        batch_ms = start.elapsed_time(end) / repeats
        images_per_sec = batch_size * 1000 / batch_ms
        print(f"배치 {batch_size} | 평균 {batch_ms:.3f} ms/배치 | 처리량 {images_per_sec:.1f} 장/초")

        # 공간 측정: 같은 입력으로 한 번 더 추론해 최대 GPU 메모리를 확인합니다.
        torch.cuda.reset_peak_memory_stats()
        model(x)
        torch.cuda.synchronize()

        peak_mib = torch.cuda.max_memory_allocated() / (1024 ** 2)
        print(f"배치 {batch_size} | 최대 GPU 메모리 {peak_mib:.1f} MiB")