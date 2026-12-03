import argparse

import torch
from torch import nn

from common import benchmark_utils
from common.accuracy_utils import evaluate_model_top1, load_validation


@torch.no_grad()
def factorize_conv(conv):
    rank = 64
    weight = conv.weight.detach()
    out_channels, in_channels, _, _ = weight.shape

    # 가중치 분해는 측정 전에 CPU에서 한 번만 수행합니다.
    matrix = weight.cpu().permute(0, 3, 1, 2).reshape(out_channels * 3, in_channels * 3)
    left, singular_values, right = torch.linalg.svd(matrix, full_matrices=False)
    scale = singular_values[:rank].sqrt()

    vertical_weight = (scale[:, None] * right[:rank]).reshape(rank, in_channels, 3, 1)
    horizontal_weight = (
        (left[:, :rank] * scale)
        .reshape(out_channels, 3, rank)
        .permute(0, 2, 1)
        .unsqueeze(2)
    )

    vertical = nn.Conv2d(
        in_channels, rank, kernel_size=(3, 1), padding=(1, 0),
        bias=False, device=weight.device, dtype=weight.dtype,
    )
    horizontal = nn.Conv2d(
        rank, out_channels, kernel_size=(1, 3), padding=(0, 1),
        bias=False, device=weight.device, dtype=weight.dtype,
    )
    vertical.weight.copy_(vertical_weight)
    horizontal.weight.copy_(horizontal_weight)

    # 중간에 활성화 함수를 넣지 않고 두 합성곱으로 원래 3×3 연산을 근사합니다.
    return nn.Sequential(vertical, horizontal)


def main():
    parser = argparse.ArgumentParser(description="layer2 저랭크 분해 0개·1개·3개를 배치 8에서 비교합니다.")
    parser.add_argument("--blocks", type=int, choices=(0, 1, 3), default=0)
    parser.add_argument("--accuracy", action="store_true", help="Imagenette Top-1 정확도를 평가합니다.")
    args = parser.parse_args()

    # m1_1의 FP32 설정을 유지하고 분해하는 블록 수만 바꿉니다.
    torch.backends.cudnn.benchmark = False
    model = benchmark_utils.load_fp32_resnet50()

    # 첫 블록은 stride=2로 크기를 줄이므로 두 번째~네 번째 블록만 사용합니다.
    for index in range(1, 1 + args.blocks):
        block = model.layer2[index]
        block.conv2 = factorize_conv(block.conv2)

    model.eval()
    benchmark_utils.print_model_info(model)
    print(f"layer2 저랭크 분해: {args.blocks}개 | 분해층 중간 채널: 64")

    if not args.accuracy:
        # 각 프로세스에서 같은 임의 입력으로 배치 8만 측정합니다.
        torch.manual_seed(0)
        benchmark_utils.BATCH_SIZES = (8,)
        benchmark_utils.run_benchmark(model)
        return

    # 기존 전처리와 라벨 매핑을 사용하며 마지막 배치의 5장도 포함합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다."
        )

    total, correct = evaluate_model_top1(model, validation, batch_size=8)
    print(f"배치 8 | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


if __name__ == "__main__":
    main()