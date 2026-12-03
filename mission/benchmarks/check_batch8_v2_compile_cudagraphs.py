import argparse

import torch
from torchvision.models import ResNet50_Weights, resnet50

from common import benchmark_utils
from common.accuracy_utils import evaluate_model_top1, load_validation


def measure_performance(model):
    # 공통 측정 함수는 기본적으로 배치 1과 8을 모두 실행합니다.
    # 이번 비교에서는 두 컴파일 모드 모두 (8, 3, 224, 224)만 측정합니다.
    benchmark_utils.BATCH_SIZES = (8,)

    # 기존 m1_4와 동일하게 예열과 본 측정 모두 FP16 AMP와 channels_last를 사용합니다.
    # 공통 함수는 예열 20회 후 CUDA 이벤트로 순전파 100회의 평균 시간을 측정합니다.
    benchmark_utils.run_benchmark(
        model,
        use_fp16_amp=True,
        use_channels_last=True,
    )

    # 공통 함수는 마지막 순전파 1회 직전에 메모리 피크를 초기화하고,
    # GPU 작업이 끝난 후 최대 할당 메모리를 출력합니다.
    # 여기서 같은 구간의 예약 메모리를 읽으면 두 수치를 함께 비교할 수 있습니다.
    reserved_mib = torch.cuda.max_memory_reserved() / (1024 ** 2)
    print(f"배치 8 | 최대 GPU 예약 메모리 {reserved_mib:.1f} MiB")


def measure_accuracy(model):
    # 기존 평가 함수의 전처리와 라벨 매핑을 사용해야 이전 Top-1과 비교할 수 있습니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"검증 이미지가 {len(validation):,}장입니다. "
            "~/datasets에 Imagenette 320px 검증 세트 3,925장이 있는지 확인해 주세요."
        )

    # 마지막 배치에 남은 5장까지 포함해 전체 정답 수를 계산합니다.
    total, correct = evaluate_model_top1(
        model,
        validation,
        batch_size=8,
        use_fp16_amp=True,
        use_channels_last=True,
    )
    print(f"배치 8 | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


def main():
    parser = argparse.ArgumentParser(description="배치 8에서 두 컴파일 모드를 비교합니다.")
    parser.add_argument(
        "--mode",
        required=True,
        choices=("max-autotune-no-cudagraphs", "max-autotune"),
    )
    parser.add_argument("--accuracy", action="store_true", help="Imagenette Top-1을 측정합니다.")
    args = parser.parse_args()

    benchmark_utils.require_cuda()

    # 두 프로세스에서 같은 임의 입력을 만들고, 기존 배치 8 실험의 cuDNN 설정을 유지합니다.
    torch.manual_seed(0)
    torch.backends.cudnn.benchmark = False

    # V2 원본 모델을 그대로 사용하므로 저랭크 분해는 0개입니다.
    # m1_4처럼 가중치는 channels_last로 배치하고, FP16 AMP는 실제 순전파 때 적용합니다.
    weights = ResNet50_Weights.IMAGENET1K_V2
    model = resnet50(weights=weights).eval().to(
        device="cuda",
        memory_format=torch.channels_last,
    )
    benchmark_utils.print_model_info(model)
    print(f"PyTorch {torch.__version__} | CUDA {torch.version.cuda}")
    print(f"설정: V2 | 배치 8 | 224×224 | FP16 AMP | channels_last | 분해 0개 | {args.mode}")

    # 두 실험에서 바꾸는 값은 컴파일 모드 하나입니다.
    # 성능 측정 시 최초 컴파일은 첫 순전파, 즉 공통 함수의 예열 중에 시작됩니다.
    model = torch.compile(model, mode=args.mode)

    if args.accuracy:
        measure_accuracy(model)
    else:
        measure_performance(model)


if __name__ == "__main__":
    main()