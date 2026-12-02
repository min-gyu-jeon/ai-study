# 새 파일: benchmarks/check_batch8_compile.py
import argparse

import torch

from common import benchmark_utils


def main():
    parser = argparse.ArgumentParser(description="배치 8에서 m1_4의 컴파일 효과를 측정합니다.")
    parser.add_argument("--compile", action="store_true", help="torch.compile 기본 모드를 적용합니다.")
    args = parser.parse_args()

    # 기존 m1_4와 동일하게 cuDNN 자동 튜닝을 끄고 channels_last를 사용합니다.
    torch.backends.cudnn.benchmark = False
    model = benchmark_utils.load_fp32_resnet50(use_channels_last=True)
    benchmark_utils.print_model_info(model)

    if args.compile:
        # 첫 컴파일은 예열 중에 수행해 반복 추론 시간에서 제외합니다.
        model = torch.compile(model, mode="default")

    # 두 설정 모두 같은 입력 크기와 FP16 AMP 조건에서 측정합니다.
    benchmark_utils.BATCH_SIZES = (8,)
    benchmark_utils.run_benchmark(
        model,
        use_fp16_amp=True,
        use_channels_last=True,
    )


if __name__ == "__main__":
    main()