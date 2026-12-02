from copy import deepcopy

import torch

from common.accuracy_utils import evaluate_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info


def main():
    baseline_model = load_fp32_resnet50()
    print_model_info(baseline_model)

    # 같은 가중치를 복사해 메모리 배치와 실행 정밀도의 영향만 비교합니다.
    candidate_model = deepcopy(baseline_model).to(memory_format=torch.channels_last)
    validation = load_validation()
    total, baseline_top1, candidate_top1 = evaluate_top1(
        baseline_model,
        candidate_model,
        validation,
        use_fp16_amp=True,
        use_channels_last=True,
    )
    print("검증 데이터: Imagenette 320px val | 배치 8")
    print(f"검증 이미지: {total:,}장")
    print(f"m1_1 FP32 기준선 Top-1: {baseline_top1:.2f}%")
    print(f"m1_4 FP16 AMP + channels_last Top-1: {candidate_top1:.2f}%")
    print(f"정확도 변화 (m1_4 - m1_1): {candidate_top1 - baseline_top1:+.2f}%p")


if __name__ == "__main__":
    main()
