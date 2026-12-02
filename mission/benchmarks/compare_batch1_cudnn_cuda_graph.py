# 새 파일: benchmarks/compare_batch1_cudnn_cuda_graph.py
import argparse

import torch

from benchmarks.check_batch1_cuda_graph import capture_forward
from common import benchmark_utils


def main():
    parser = argparse.ArgumentParser(description="배치 1에서 cuDNN 자동 튜닝과 CUDA Graph를 비교합니다.")
    parser.add_argument("method", choices=("cudnn", "cuda-graph"))
    args = parser.parse_args()

    # 동일한 FP32 모델에서 두 최적화를 각각 단독으로 적용합니다.
    torch.backends.cudnn.benchmark = args.method == "cudnn"
    model = benchmark_utils.load_fp32_resnet50()
    benchmark_utils.print_model_info(model)
    print(f"측정 설정: {args.method}")

    # 별도 프로세스로 실행해도 두 설정에 같은 벤치마크 입력을 사용합니다.
    torch.manual_seed(0)
    benchmark_utils.BATCH_SIZES = (1,)

    # CUDA Graph 캡처는 측정 전에 끝내고, 반복 추론에는 새 입력 복사를 포함합니다.
    forward = capture_forward(model) if args.method == "cuda-graph" else model
    benchmark_utils.run_benchmark(forward)

    reserved_mib = torch.cuda.memory_reserved() / (1024 ** 2)
    print(f"측정 직후 GPU 예약 메모리: {reserved_mib:.1f} MiB")


if __name__ == "__main__":
    main()