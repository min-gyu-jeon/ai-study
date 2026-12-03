import argparse

import torch
from torch import nn

from common.accuracy_utils import evaluate_model_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark


@torch.no_grad()
def apply_low_rank_conv(model):
    # layer2의 두 번째 Bottleneck에서 가운데 3×3 합성곱만 바꿉니다.
    block = model.layer2[1]
    conv = block.conv2
    rank = 64
    out_channels, in_channels, _, _ = conv.weight.shape

    # 출력 채널·가로 축과 입력 채널·세로 축을 묶어 SVD로 나눕니다.
    # 가중치 분해는 벤치마크 전에 CPU에서 한 번만 수행합니다.
    weight = conv.weight.detach().cpu()
    matrix = weight.permute(0, 3, 1, 2).reshape(out_channels * 3, in_channels * 3)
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
        bias=False, device=conv.weight.device, dtype=conv.weight.dtype,
    )
    horizontal = nn.Conv2d(
        rank, out_channels, kernel_size=(1, 3), padding=(0, 1),
        bias=False, device=conv.weight.device, dtype=conv.weight.dtype,
    )
    vertical.weight.copy_(vertical_weight)
    horizontal.weight.copy_(horizontal_weight)

    # 두 합성곱 사이에 활성화 함수를 넣지 않아 원래 3×3 연산을 근사합니다.
    block.conv2 = nn.Sequential(vertical, horizontal)
    model.eval()


def main():
    parser = argparse.ArgumentParser(description="ResNet-50 합성곱 한 층의 저랭크 분해를 비교합니다.")
    parser.add_argument("--low-rank", action="store_true", help="중간 64채널로 분해합니다.")
    parser.add_argument("--accuracy-batch", type=int, choices=(1, 8), help="Top-1 평가 배치를 지정합니다.")
    args = parser.parse_args()

    # 두 모델 모두 m1_1의 FP32 설정을 유지하고 저랭크 분해 여부만 바꿉니다.
    torch.backends.cudnn.benchmark = False
    model = load_fp32_resnet50()
    if args.low_rank:
        apply_low_rank_conv(model)
    print_model_info(model)
    print(f"저랭크 분해: {'layer2[1].conv2, 중간 64채널' if args.low_rank else '미적용'}")

    if args.accuracy_batch is None:
        # 별도 프로세스에서도 동일한 임의 입력으로 배치 1과 8을 측정합니다.
        torch.manual_seed(0)
        run_benchmark(model)
        return

    # 기존 전처리와 라벨 매핑을 재사용하고 배치 8에서 남은 5장도 포함합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다."
        )

    total, correct = evaluate_model_top1(model, validation, batch_size=args.accuracy_batch)
    print(f"배치 {args.accuracy_batch} | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


if __name__ == "__main__":
    main()