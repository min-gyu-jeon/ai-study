import argparse

import torch

from common.accuracy_utils import evaluate_model_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark


def main():
    parser = argparse.ArgumentParser(description="m1_4의 cuDNN 자동 튜닝 실험을 실행합니다.")
    parser.add_argument("--accuracy", action="store_true", help="Imagenette 배치 8 정확도를 평가합니다.")
    parser.add_argument(
        "--no-cudnn-benchmark",
        action="store_true",
        help="기존 m1_4와 같은 설정으로 자동 튜닝을 끕니다.",
    )
    args = parser.parse_args()

    # 측정 전에 설정해 예열 중 입력 크기에 맞는 합성곱 알고리즘을 고르게 합니다.
    torch.backends.cudnn.benchmark = not args.no_cudnn_benchmark
    use_channels_last = True
    model = load_fp32_resnet50(use_channels_last=use_channels_last)
    print_model_info(model)
    print(f"cuDNN 자동 튜닝: {'켜짐' if torch.backends.cudnn.benchmark else '꺼짐'}")

    if args.accuracy:
        total, correct = evaluate_model_top1(
            model,
            load_validation(),
            batch_size=8,
            use_fp16_amp=True,
            use_channels_last=use_channels_last,
        )
        print("검증 데이터: Imagenette 320px val | 배치 8")
        print(f"검증 이미지: {total:,}장")
        print(f"Top-1 정답: {correct:,}장")
        print(f"Top-1 정확도: {100 * correct / total:.2f}%")
        return

    run_benchmark(model, use_fp16_amp=True, use_channels_last=use_channels_last)


if __name__ == "__main__":
    main()
