import argparse

import torch

from benchmarks.check_layer2_low_rank_batch8 import factorize_conv
from common import benchmark_utils
from common.accuracy_utils import evaluate_model_top1, load_validation


def main():
    parser = argparse.ArgumentParser(
        description="배치 8에서 m1_4 + torch.compile의 저랭크 분해 효과를 비교합니다."
    )
    parser.add_argument(
        "--low-rank",
        action="store_true",
        help="layer2의 두 번째부터 네 번째 Bottleneck까지 중간 64채널로 분해합니다.",
    )
    parser.add_argument("--accuracy", action="store_true", help="Imagenette Top-1 정확도를 평가합니다.")
    args = parser.parse_args()

    # 기존 배치 8 최종 설정과 동일하게 cuDNN 자동 튜닝을 끕니다.
    torch.backends.cudnn.benchmark = False
    model = benchmark_utils.load_fp32_resnet50()

    if args.low_rank:
        for block in model.layer2[1:4]:
            block.conv2 = factorize_conv(block.conv2)

    # 교체한 합성곱도 포함해 두 모델의 가중치를 같은 메모리 형식으로 맞춥니다.
    model = model.to(memory_format=torch.channels_last).eval()
    benchmark_utils.print_model_info(model)
    print(f"설정: FP16 AMP + channels_last + torch.compile(default), 저랭크 분해 {3 if args.low_rank else 0}개")

    # 두 설정 모두 기본 모드로 컴파일합니다. 성능 측정은 예열 이후 시작합니다.
    model = torch.compile(model, mode="default")

    if not args.accuracy:
        # 별도 프로세스에서도 두 설정에 같은 임의 입력을 사용합니다.
        torch.manual_seed(0)
        benchmark_utils.BATCH_SIZES = (8,)
        benchmark_utils.run_benchmark(
            model,
            use_fp16_amp=True,
            use_channels_last=True,
        )
        return

    # 기존 전처리와 라벨 매핑을 재사용하고, 마지막 배치의 5장도 평가합니다.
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