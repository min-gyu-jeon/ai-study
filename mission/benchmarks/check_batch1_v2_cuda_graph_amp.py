import argparse

import torch
from torchvision.models import ResNet50_Weights, resnet50

from common import benchmark_utils
from common.accuracy_utils import evaluate_model_top1, load_validation
from evaluation.check_cuda_graph_accuracy import CUDAGraphModel


def build_graph_model(use_amp):
    # 기존 배치 1 최종 설정과 동일하게 cuDNN 자동 튜닝을 끕니다.
    torch.backends.cudnn.benchmark = False
    weights = ResNet50_Weights.IMAGENET1K_V2
    model = resnet50(weights=weights).to("cuda").eval()
    benchmark_utils.print_model_info(model)

    # CUDA Graph는 캡처한 연산을 그대로 재생하므로 예열·캡처 시점에 AMP를 적용합니다.
    # 캐시를 꺼서 예열에서 임시로 변환한 가중치를 캡처가 참조하지 않도록 합니다.
    with torch.autocast("cuda", dtype=torch.float16, enabled=use_amp, cache_enabled=False):
        return CUDAGraphModel(model).eval()


def measure_performance(model):
    # 두 모드에 같은 입력을 주고, 기존 함수로 배치 1만 측정합니다.
    torch.manual_seed(0)
    benchmark_utils.BATCH_SIZES = (1,)

    # 예열 20회 후 순전파 100회의 평균을 측정합니다.
    # 매회 새 입력을 Graph의 고정 버퍼로 복사하는 시간도 포함됩니다.
    benchmark_utils.run_benchmark(model)

    # 공통 함수가 마지막 순전파 직전에 피크를 초기화하고 최대 할당량을 출력합니다.
    # 바로 이어서 같은 측정 구간의 최대 예약량을 읽습니다.
    reserved_mib = torch.cuda.max_memory_reserved() / (1024 ** 2)
    print(f"배치 1 | 최대 GPU 예약 메모리 {reserved_mib:.1f} MiB")


def measure_accuracy(model):
    # 이전 실험과 같은 전처리와 클래스 매핑으로 3,925장을 한 장씩 평가합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"검증 이미지가 {len(validation):,}장입니다. "
            "~/datasets의 Imagenette 320px 검증 세트에 3,925장이 있는지 확인해 주세요."
        )

    total, correct = evaluate_model_top1(model, validation, batch_size=1)
    print(f"배치 1 | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


def main():
    parser = argparse.ArgumentParser(description="배치 1 V2 CUDA Graph의 FP32와 FP16 AMP 비교")
    parser.add_argument("--precision", choices=("fp32", "fp16-amp"), required=True)
    parser.add_argument("--accuracy", action="store_true", help="Imagenette Top-1 평가")
    args = parser.parse_args()

    benchmark_utils.require_cuda()
    print(f"PyTorch {torch.__version__} | CUDA {torch.version.cuda}")
    print(f"설정: V2 | 입력 (1, 3, 224, 224) | CUDA Graph | {args.precision}")
    model = build_graph_model(use_amp=args.precision == "fp16-amp")

    if args.accuracy:
        measure_accuracy(model)
    else:
        measure_performance(model)


if __name__ == "__main__":
    main()