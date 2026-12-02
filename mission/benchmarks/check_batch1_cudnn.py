import torch

from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark


def main():
    # 예열 중에 입력 크기에 맞는 합성곱 알고리즘을 탐색합니다.
    torch.backends.cudnn.benchmark = True

    model = load_fp32_resnet50()
    print_model_info(model)
    run_benchmark(model)


if __name__ == "__main__":
    main()
