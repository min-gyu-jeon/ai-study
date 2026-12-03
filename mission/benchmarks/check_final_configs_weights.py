import argparse

import torch
from torchvision.models import ResNet50_Weights, resnet50

from benchmarks.check_layer2_low_rank_batch8 import factorize_conv
from common import benchmark_utils
from common.accuracy_utils import evaluate_model_top1, load_validation
from evaluation.check_cuda_graph_accuracy import CUDAGraphModel


def main():
    parser = argparse.ArgumentParser(
        description="배치별 최종 설정에서 ResNet-50 V1·V2 가중치를 비교합니다."
    )
    parser.add_argument("--weights", choices=("v1", "v2"), required=True)
    parser.add_argument("--batch-size", type=int, choices=(1, 8), required=True)
    parser.add_argument("--accuracy", action="store_true", help="Imagenette Top-1을 평가합니다.")
    args = parser.parse_args()

    benchmark_utils.require_cuda()
    # 두 배치의 기존 최종 설정과 동일하게 cuDNN 자동 튜닝을 끕니다.
    torch.backends.cudnn.benchmark = False
    weights = (
        benchmark_utils.RESNET50_WEIGHTS
        if args.weights == "v1"
        else ResNet50_Weights.IMAGENET1K_V2
    )
    model = resnet50(weights=weights).to("cuda").eval()
    benchmark_utils.print_model_info(model)
    print(f"사전학습 가중치: {weights.name}")

    use_amp_and_channels_last = args.batch_size == 8
    if use_amp_and_channels_last:
        # 선택한 V1 또는 V2 원본에서 두 번째~네 번째 블록의 분해 가중치를 다시 계산합니다.
        for block in model.layer2[1:4]:
            block.conv2 = factorize_conv(block.conv2)
        model = model.to(memory_format=torch.channels_last).eval()
        model = torch.compile(model, mode="default")
        print("설정: 배치 8 · FP16 AMP + channels_last + torch.compile(default) + 저랭크 분해 3개")
    else:
        # 배치 1은 기존 CUDA Graph 캡처와 입력 복사 방식을 재사용합니다.
        model = CUDAGraphModel(model).eval()
        print("설정: 배치 1 · FP32 + CUDA Graph")

    if not args.accuracy:
        # 별도 프로세스에서도 같은 배치의 V1·V2에 동일한 임의 입력을 사용합니다.
        torch.manual_seed(0)
        benchmark_utils.BATCH_SIZES = (args.batch_size,)
        benchmark_utils.run_benchmark(
            model,
            use_fp16_amp=use_amp_and_channels_last,
            use_channels_last=use_amp_and_channels_last,
        )
        return

    # 두 가중치에 기존 V1 전처리와 라벨 매핑을 똑같이 적용합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다."
        )

    total, correct = evaluate_model_top1(
        model,
        validation,
        batch_size=args.batch_size,
        use_fp16_amp=use_amp_and_channels_last,
        use_channels_last=use_amp_and_channels_last,
    )
    print(f"배치 {args.batch_size} | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


if __name__ == "__main__":
    main()