import argparse

import torch
from torchvision.models import ResNet50_Weights, resnet50

from common.accuracy_utils import evaluate_model_top1, load_validation
from common.benchmark_utils import RESNET50_WEIGHTS, print_model_info, require_cuda


def main():
    parser = argparse.ArgumentParser(description="ResNet-50 V1·V2 가중치의 Top-1 정확도를 비교합니다.")
    parser.add_argument("--weights", choices=("v1", "v2"), required=True)
    parser.add_argument("--batch-size", type=int, choices=(1, 8), required=True)
    args = parser.parse_args()

    require_cuda()
    torch.backends.cudnn.benchmark = False
    weights = RESNET50_WEIGHTS if args.weights == "v1" else ResNet50_Weights.IMAGENET1K_V2
    model = resnet50(weights=weights).to("cuda").eval()
    print_model_info(model)
    print(f"사전학습 가중치: {weights.name}")

    # 두 모델 모두 기존 V1 전처리와 ImageNet 라벨 매핑을 사용합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다."
        )

    total, correct = evaluate_model_top1(model, validation, batch_size=args.batch_size)
    print(f"배치 {args.batch_size} | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


if __name__ == "__main__":
    main()