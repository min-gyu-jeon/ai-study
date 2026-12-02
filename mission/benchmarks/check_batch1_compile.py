import torch

from common import benchmark_utils
from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark


def main():
    # 예열 중에 입력 크기에 맞는 합성곱 알고리즘을 탐색합니다.
    torch.backends.cudnn.benchmark = True

    model = load_fp32_resnet50()
    print_model_info(model)
    # 첫 컴파일은 예열 중에 수행해 반복 추론 시간에서 제외합니다.
    model = torch.compile(model, mode="default")

    # 이번 실험은 배치 1만 측정합니다.
    benchmark_utils.BATCH_SIZES = (1,)
    run_benchmark(model)


if __name__ == "__main__":
    main()
