import argparse

import torch

from common.accuracy_utils import evaluate_model_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info


def main():
    parser = argparse.ArgumentParser(description="Imagenette에서 배치 1 Top-1 정확도를 평가합니다.")
    parser.add_argument(
        "--cudnn-benchmark",
        action="store_true",
        help="cuDNN 합성곱 알고리즘 자동 튜닝을 켭니다.",
    )
    args = parser.parse_args()

    # 각 설정을 별도 실행해 이전 실행의 합성곱 알고리즘 캐시가 섞이지 않게 합니다.
    torch.backends.cudnn.benchmark = args.cudnn_benchmark
    model = load_fp32_resnet50()
    print_model_info(model)
    print(f"cuDNN 자동 튜닝: {'켜짐' if args.cudnn_benchmark else '꺼짐'}")
    print("검증 데이터: Imagenette 320px val | 입력 크기 (1, 3, 224, 224)")

    total, correct = evaluate_model_top1(model, load_validation(), batch_size=1)
    print(f"검증 이미지: {total:,}장")
    print(f"Top-1 정답: {correct:,}장")
    print(f"Top-1 정확도: {100 * correct / total:.2f}%")


if __name__ == "__main__":
    main()
