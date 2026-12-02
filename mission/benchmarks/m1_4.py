from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark


def main():
    use_channels_last = True
    model = load_fp32_resnet50(use_channels_last=use_channels_last)
    print_model_info(model)
    run_benchmark(model, use_fp16_amp=True, use_channels_last=use_channels_last)


if __name__ == "__main__":
    main()
