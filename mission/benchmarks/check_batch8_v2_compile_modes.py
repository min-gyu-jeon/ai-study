import argparse

import torch
from torchvision.models import ResNet50_Weights, resnet50

from benchmarks.check_layer2_low_rank_batch8 import factorize_conv
from common import benchmark_utils
from common.accuracy_utils import evaluate_model_top1, load_validation


def main():
    parser = argparse.ArgumentParser(
        description="배치 8에서 ResNet-50 V2의 torch.compile 모드를 비교합니다."
    )
    parser.add_argument(
        "--mode",
        choices=("default", "max-autotune-no-cudagraphs"),
        required=True,
    )
    parser.add_argument("--accuracy", action="store_true", help="Imagenette Top-1을 평가합니다.")
    args = parser.parse_args()

    benchmark_utils.require_cuda()
    # 기존 배치 8 설정을 유지하고 컴파일 모드만 바꿉니다.
    torch.backends.cudnn.benchmark = False
    weights = ResNet50_Weights.IMAGENET1K_V2
    model = resnet50(weights=weights).to("cuda").eval()

    # V2 원본의 layer2 두 번째~네 번째 블록을 중간 64채널로 분해합니다.
    for block in model.layer2[1:4]:
        block.conv2 = factorize_conv(block.conv2)

    # 교체한 합성곱도 같은 메모리 형식을 사용하도록 분해 후 변환합니다.
    model = model.to(memory_format=torch.channels_last).eval()
    benchmark_utils.print_model_info(model)
    print(f"사전학습 가중치: {weights.name}")
    print(f"설정: 배치 8 · FP16 AMP + channels_last + 저랭크 분해 3개 · {args.mode}")
    model = torch.compile(model, mode=args.mode)

    if not args.accuracy:
        # 같은 임의 입력을 사용하며, 최초 컴파일과 튜닝은 예열 중에 수행됩니다.
        torch.manual_seed(0)
        benchmark_utils.BATCH_SIZES = (8,)
        benchmark_utils.run_benchmark(
            model,
            use_fp16_amp=True,
            use_channels_last=True,
        )
        return

    # 두 모드에 기존 전처리와 라벨 매핑을 동일하게 적용하고 마지막 5장도 평가합니다.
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