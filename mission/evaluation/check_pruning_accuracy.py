from copy import deepcopy

from common.accuracy_utils import evaluate_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info
from common.pruning import prune_resnet50


def main():
    model = load_fp32_resnet50()
    # 채널을 제거하기 전에 기준 모델을 복사해 동일한 사전학습 가중치로 비교합니다.
    baseline_model = deepcopy(model)
    before, after = prune_resnet50(model)
    print(f"파라미터 수: {before:,} → {after:,}")
    print_model_info(model)

    validation = load_validation()
    total, baseline_top1, pruned_top1 = evaluate_top1(baseline_model, model, validation)
    print(f"검증 이미지: {total:,}장")
    print(f"FP32 기준선 Top-1: {baseline_top1:.2f}%")
    print(f"프루닝 모델 Top-1: {pruned_top1:.2f}%")
    print(f"정확도 변화 (프루닝 - 기준선): {pruned_top1 - baseline_top1:+.2f}%p")


if __name__ == "__main__":
    main()
