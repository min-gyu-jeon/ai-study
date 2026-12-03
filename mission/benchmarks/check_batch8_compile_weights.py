import argparse

import torch
from torchvision.models import ResNet50_Weights, resnet50

from common import benchmark_utils
from common.accuracy_utils import evaluate_model_top1, load_validation


def main():
    parser = argparse.ArgumentParser(
        description="배치 8의 m1_4 + torch.compile(default)에서 V1·V2 가중치를 비교합니다."
    )
    parser.add_argument("--weights", choices=("v1", "v2"), required=True)
    parser.add_argument("--accuracy", action="store_true", help="Imagenette Top-1 정확도를 평가합니다.")
    args = parser.parse_args()

    benchmark_utils.require_cuda()

    # 기존 m1_4의 실행 조건을 유지하고 사전학습 가중치만 바꿉니다.
    torch.backends.cudnn.benchmark = False
    weights = (
        benchmark_utils.RESNET50_WEIGHTS
        if args.weights == "v1"
        else ResNet50_Weights.IMAGENET1K_V2
    )
    model = resnet50(weights=weights).to(
        device="cuda", memory_format=torch.channels_last
    ).eval()
    benchmark_utils.print_model_info(model)
    print(f"사전학습 가중치: {weights.name}")
    print("설정: 배치 8 · FP16 AMP + channels_last + torch.compile(default)")
    model = torch.compile(model, mode="default")

    if not args.accuracy:
        # 두 설정에 같은 임의 입력을 사용하고, 최초 컴파일은 예열 중에 처리합니다.
        torch.manual_seed(0)
        benchmark_utils.BATCH_SIZES = (8,)
        benchmark_utils.run_benchmark(
            model,
            use_fp16_amp=True,
            use_channels_last=True,
        )
        return

    # 두 가중치에 기존 V1 전처리와 라벨 매핑을 적용하고 마지막 5장도 평가합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다."
        )

    total, correct = evaluate_model_top1(
        model,
        validation,
        batch_size=8,
        use_fp16_amp=True,
        use_channels_last=True,
    )
    print(f"배치 8 | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


if __name__ == "__main__":
    main()