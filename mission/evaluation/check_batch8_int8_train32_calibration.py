import random
from collections import defaultdict
from pathlib import Path

import torch
from torch.ao.quantization import MinMaxObserver, QConfig, convert, prepare
from torch.utils.data import DataLoader, Subset
from torchvision.datasets import ImageFolder
from torchvision.models.quantization import resnet50

from benchmarks.m1_5 import build_int8_resnet50
from common.accuracy_utils import _validation_batches, load_validation
from common.benchmark_utils import RESNET50_WEIGHTS, require_cuda


BATCH_SIZE = 8
CALIBRATION_SIZE = 32
VALIDATION_SIZE = 3925


def make_calibration_loader():
    train_dir = Path.home() / "datasets" / "imagenette2-320" / "train"
    if not train_dir.is_dir():
        raise FileNotFoundError(f"Imagenette 학습 폴더를 확인해 주세요: {train_dir}")

    # 평가와 같은 V1 전처리를 사용해 RGB 사진을 3×224×224 입력으로 만듭니다.
    train = ImageFolder(train_dir, transform=RESNET50_WEIGHTS.transforms())
    if len(train.classes) != 10:
        raise ValueError(f"학습 폴더에서 클래스 10개가 필요하지만 {len(train.classes)}개입니다.")

    by_class = defaultdict(list)
    for index, label in enumerate(train.targets):
        by_class[label].append(index)

    # 10개 클래스에 먼저 3장씩 배정하고, 시드로 고른 두 클래스에 1장씩 더 배정합니다.
    rng = random.Random(0)
    per_class, remainder = divmod(CALIBRATION_SIZE, len(train.classes))
    extra_classes = set(rng.sample(range(len(train.classes)), remainder))
    selected = []

    for label, class_name in enumerate(train.classes):
        count = per_class + int(label in extra_classes)
        candidates = by_class[label]
        if len(candidates) < count:
            raise ValueError(f"{class_name}에 보정용 사진이 {count}장 이상 필요합니다.")

        indices = rng.sample(candidates, count)
        selected.extend(indices)
        filenames = [Path(train.samples[i][0]).name for i in indices]
        print(f"보정 사진 | {class_name} | {count}장 | {', '.join(filenames)}")

    # 클래스별로 연속해서 넣지 않도록 섞되, 매번 같은 4개 배치를 재현합니다.
    rng.shuffle(selected)
    return DataLoader(Subset(train, selected), batch_size=BATCH_SIZE, shuffle=False)


def build_train_calibrated_model(loader):
    # 기존 m1_5와 같은 순서로 V1 모델을 융합하고 같은 INT8 관찰기를 붙입니다.
    model = resnet50(weights=RESNET50_WEIGHTS, quantize=False).eval()
    model.fuse_model()
    model = model.to("cuda")

    observer = MinMaxObserver.with_args(
        dtype=torch.qint8,
        qscheme=torch.per_tensor_symmetric,
    )
    model.qconfig = QConfig(activation=observer, weight=observer)
    prepare(model, inplace=True)

    # 이 단계에서만 입력을 바꿉니다. 정답 라벨은 쓰지 않고 관찰기의 범위만 갱신합니다.
    with torch.no_grad():
        for images, _ in loader:
            model(images.to("cuda"))

    convert(model, inplace=True)
    return model


@torch.inference_mode()
def compare_top1(baseline, candidate, validation):
    baseline_correct = 0
    candidate_correct = 0
    total = 0

    # 기존 ImageNet 라벨 매핑을 재사용해 두 모델에 같은 이미지와 정답을 전달합니다.
    # 3,925장은 8로 나누어떨어지지 않으므로 마지막 5장도 포함합니다.
    for images, targets in _validation_batches(validation, "cuda", BATCH_SIZE):
        baseline_predictions = baseline(images).argmax(dim=1)
        candidate_predictions = candidate(images).argmax(dim=1)
        baseline_correct += (baseline_predictions == targets).sum().item()
        candidate_correct += (candidate_predictions == targets).sum().item()
        total += targets.numel()

    if total != VALIDATION_SIZE:
        raise RuntimeError(f"실제 평가 수가 {total:,}장입니다. 검증 세트를 확인해 주세요.")

    for name, correct in (
        ("기존 INT8 · 잡음 32개 보정", baseline_correct),
        ("후보 INT8 · train 사진 32장 보정", candidate_correct),
    ):
        print(f"{name} | Top-1 {100 * correct / total:.2f}% | 정답 {correct:,}/{total:,}장")

    difference = candidate_correct - baseline_correct
    print(f"후보 − 기존 | Top-1 {100 * difference / total:+.2f}%p | 정답 {difference:+,}장")


def main():
    require_cuda()
    validation = load_validation()
    if len(validation) != VALIDATION_SIZE:
        raise ValueError(f"Imagenette val이 {len(validation):,}장입니다. 3,925장이 필요합니다.")

    print(f"GPU: {torch.cuda.get_device_name()} | 가중치: {RESNET50_WEIGHTS.name}")
    print("입력: 3×224×224 | 배치 8 | 보정 32개씩 | 평가: Imagenette val 3,925장")
    loader = make_calibration_loader()

    print("기존 m1_5를 원래 함수로 보정합니다.")
    baseline = build_int8_resnet50()
    print("후보 모델을 Imagenette train 사진으로 보정합니다.")
    candidate = build_train_calibrated_model(loader)

    print("두 모델의 Top-1을 비교합니다.")
    compare_top1(baseline, candidate, validation)


if __name__ == "__main__":
    main()