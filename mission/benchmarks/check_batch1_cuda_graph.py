# 새 파일: benchmarks/check_batch1_cuda_graph.py
import argparse

import torch

from common import benchmark_utils


@torch.inference_mode()
def capture_forward(model):
    weight = next(model.parameters())
    static_images = torch.zeros(
        (1, *benchmark_utils.INPUT_SHAPE),
        device=weight.device,
        dtype=weight.dtype,
    )

    # 별도 CUDA 스트림에서 예열해 첫 실행의 초기화 비용을 캡처 전에 처리합니다.
    current_stream = torch.cuda.current_stream()
    warmup_stream = torch.cuda.Stream()
    warmup_stream.wait_stream(current_stream)
    with torch.cuda.stream(warmup_stream):
        for _ in range(benchmark_utils.WARMUP_STEPS):
            model(static_images)
    current_stream.wait_stream(warmup_stream)

    graph = torch.cuda.CUDAGraph()
    with torch.cuda.graph(graph):
        static_scores = model(static_images)

    def replay(images):
        # CUDA Graph는 같은 메모리 주소를 재사용하므로 새 입력값을 복사합니다.
        # 반복 추론 시간에는 이 GPU 내부 복사도 포함됩니다.
        static_images.copy_(images)
        graph.replay()
        return static_scores

    return replay


def main():
    parser = argparse.ArgumentParser(description="배치 1에서 FP32와 CUDA Graph를 비교합니다.")
    parser.add_argument("--cuda-graph", action="store_true", help="CUDA Graph를 적용합니다.")
    args = parser.parse_args()

    # m1_1과 같은 FP32 설정에서 CUDA Graph 적용 여부만 바꿉니다.
    torch.backends.cudnn.benchmark = False
    model = benchmark_utils.load_fp32_resnet50()
    benchmark_utils.print_model_info(model)
    print(f"CUDA Graph: {'적용' if args.cuda_graph else '미적용'}")

    benchmark_utils.BATCH_SIZES = (1,)
    forward = capture_forward(model) if args.cuda_graph else model
    benchmark_utils.run_benchmark(forward)

    # Graph가 사용하는 메모리 풀을 비교할 수 있도록 예약량도 기록합니다.
    reserved_mib = torch.cuda.memory_reserved() / (1024 ** 2)
    print(f"측정 직후 GPU 예약 메모리: {reserved_mib:.1f} MiB")


if __name__ == "__main__":
    main()