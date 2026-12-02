from contextlib import nullcontext
from pathlib import Path

import torch
from torch.utils.data import DataLoader
from torchvision.datasets import Imagenette

from common.benchmark_utils import RESNET50_WEIGHTS


def load_validation():
    # 같은 사전학습 가중치에 맞춘 전처리를 두 모델에 적용합니다.
    return Imagenette(
        root=Path.home() / "datasets",
        split="val",
        size="320px",
        transform=RESNET50_WEIGHTS.transforms(),
    )


def _validation_batches(validation, device, batch_size):
    loader = DataLoader(validation, batch_size=batch_size, shuffle=False)

    # Imagenette의 10개 라벨을 ResNet-50의 1,000개 출력 클래스 번호에 대응시킵니다.
    categories = RESNET50_WEIGHTS.meta["categories"]
    class_ids = torch.tensor(
        [categories.index(names[0]) for names in validation.classes],
        device=device,
    )

    for images, labels in loader:
        yield images.to(device), class_ids[labels.to(device)]


def _predict_top1(model, images, *, use_fp16_amp, use_channels_last):
    if use_channels_last:
        # 입력의 크기와 값을 유지하면서 모델의 가중치와 메모리 배치를 맞춥니다.
        images = images.contiguous(memory_format=torch.channels_last)
    precision = torch.autocast("cuda", dtype=torch.float16) if use_fp16_amp else nullcontext()
    with precision:
        return model(images).argmax(dim=1)


@torch.inference_mode()
def evaluate_model_top1(
    model,
    validation,
    *,
    batch_size,
    use_fp16_amp=False,
    use_channels_last=False,
):
    device = next(model.parameters()).device
    correct = 0
    total = 0
    for images, targets in _validation_batches(validation, device, batch_size):
        predictions = _predict_top1(
            model,
            images,
            use_fp16_amp=use_fp16_amp,
            use_channels_last=use_channels_last,
        )
        correct += (predictions == targets).sum().item()
        total += targets.numel()

    return total, correct


@torch.inference_mode()
def evaluate_top1(
    baseline_model,
    candidate_model,
    validation,
    *,
    use_fp16_amp=False,
    use_channels_last=False,
):
    device = next(candidate_model.parameters()).device

    baseline_correct = 0
    candidate_correct = 0
    total = 0
    for images, targets in _validation_batches(validation, device, batch_size=8):
        # 기준선은 FP32로 실행하고 비교 모델에만 최적화 설정을 적용합니다.
        baseline_predictions = baseline_model(images).argmax(dim=1)
        candidate_predictions = _predict_top1(
            candidate_model,
            images,
            use_fp16_amp=use_fp16_amp,
            use_channels_last=use_channels_last,
        )

        baseline_correct += (baseline_predictions == targets).sum().item()
        candidate_correct += (candidate_predictions == targets).sum().item()
        total += targets.numel()

    return total, 100 * baseline_correct / total, 100 * candidate_correct / total
