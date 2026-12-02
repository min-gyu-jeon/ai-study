from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark


def main():
    model = load_fp32_resnet50()
    print_model_info(model)
    run_benchmark(model, use_fp16_amp=True)


if __name__ == "__main__":
    main()
