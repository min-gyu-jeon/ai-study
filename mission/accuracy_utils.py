from contextlib import nullcontext
from pathlib import Path

import torch
from torch.utils.data import DataLoader
from torchvision.datasets import Imagenette

from benchmark_utils import RESNET50_WEIGHTS


def load_validation():
    # 같은 사전학습 가중치에 맞춘 전처리를 두 모델에 적용합니다.
    return Imagenette(
        root=Path.home() / "datasets",
        split="val",
        size="320px",
        transform=RESNET50_WEIGHTS.transforms(),
    )


@torch.inference_mode()
def evaluate_top1(
    baseline_model,
    candidate_model,
    validation,
    *,
    use_fp16_amp=False,
    use_channels_last=False,
):
    loader = DataLoader(validation, batch_size=8, shuffle=False)
    device = next(candidate_model.parameters()).device

    # Imagenette의 10개 라벨을 ResNet-50의 1,000개 출력 클래스 번호에 대응시킵니다.
    categories = RESNET50_WEIGHTS.meta["categories"]
    class_ids = torch.tensor(
        [categories.index(names[0]) for names in validation.classes],
        device=device,
    )

    baseline_correct = 0
    candidate_correct = 0
    total = 0
    for images, labels in loader:
        images = images.to(device)
        targets = class_ids[labels.to(device)]

        # 기준선은 FP32로 실행하고 비교 모델에만 최적화 설정을 적용합니다.
        baseline_predictions = baseline_model(images).argmax(dim=1)
        candidate_images = images
        if use_channels_last:
            # 입력의 크기와 값을 유지하면서 비교 모델의 가중치와 메모리 배치를 맞춥니다.
            candidate_images = images.contiguous(memory_format=torch.channels_last)
        precision = torch.autocast("cuda", dtype=torch.float16) if use_fp16_amp else nullcontext()
        with precision:
            candidate_predictions = candidate_model(candidate_images).argmax(dim=1)

        baseline_correct += (baseline_predictions == targets).sum().item()
        candidate_correct += (candidate_predictions == targets).sum().item()
        total += targets.numel()

    return total, 100 * baseline_correct / total, 100 * candidate_correct / total
