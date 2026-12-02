# 새 파일: evaluation/check_batch8_compile_accuracy.py
import argparse

import torch

from common.accuracy_utils import evaluate_model_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info


def main():
    parser = argparse.ArgumentParser(
        description="Imagenette에서 배치 8 m1_4의 컴파일 적용 전후 Top-1 정확도를 비교합니다."
    )
    parser.add_argument("--compile", action="store_true", help="torch.compile 기본 모드를 적용합니다.")
    args = parser.parse_args()

    # 기존 m1_4와 같은 설정에서 컴파일 적용 여부만 바꿉니다.
    torch.backends.cudnn.benchmark = False
    model = load_fp32_resnet50(use_channels_last=True)
    print_model_info(model)

    if args.compile:
        model = torch.compile(model, mode="default")

    # 기존 전처리와 라벨 매핑을 사용하며, 배치 8로 나누고 남은 5장도 평가합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다."
        )

    total, correct = evaluate_model_top1(
        model,
        validation,
        batch_size=8,
        use_fp16_amp=True,
        use_channels_last=True,
    )
    print("검증 데이터: Imagenette 320px val | 배치 8")
    print(f"Top-1 정답: {correct:,}/{total:,}장")
    print(f"Top-1 정확도: {100 * correct / total:.2f}%")


if __name__ == "__main__":
    main()