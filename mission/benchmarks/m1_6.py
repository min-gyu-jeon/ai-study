from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark
from common.pruning import prune_resnet50


def main():
    model = load_fp32_resnet50()
    before, after = prune_resnet50(model)
    print(f"파라미터 수: {before:,} → {after:,}")
    print_model_info(model)
    run_benchmark(model)


if __name__ == "__main__":
    main()
