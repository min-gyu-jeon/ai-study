import torch

from benchmarks.m1_5 import build_int8_resnet50
from common.accuracy_utils import _validation_batches, load_validation
from common.benchmark_utils import RESNET50_WEIGHTS, load_fp32_resnet50, require_cuda


def main():
    require_cuda()
    batch_size = 8
    expected_total = 3925

    validation = load_validation()
    if len(validation) != expected_total:
        raise RuntimeError(
            f"검증 이미지가 {len(validation):,}장입니다. "
            "~/datasets의 Imagenette 320px 검증 세트에 3,925장이 있는지 확인해 주세요."
        )

    # 기존 생성 함수를 호출해 m1_1의 FP32 가중치와 m1_5의 INT8 보정 조건을 재현합니다.
    # 검증 이미지는 보정에 사용하지 않고 정확도 평가에만 사용합니다.
    fp32_model = load_fp32_resnet50()
    int8_model = build_int8_resnet50()

    print(f"GPU: {torch.cuda.get_device_name()}")
    print(f"가중치: {RESNET50_WEIGHTS.name} | INT8 입력 자료형: {int8_model.quant.dtype}")
    print("평가 조건: Imagenette val 3,925장 | 배치 8 | 입력 224×224")

    fp32_correct = 0
    int8_correct = 0
    total = 0

    # 기존 평가 코드의 전처리와 ImageNet 정답 매핑을 재사용합니다.
    # 동일한 이미지 텐서를 두 모델에 전달하고, 마지막 5장도 포함합니다.
    with torch.inference_mode():
        for images, targets in _validation_batches(validation, "cuda", batch_size):
            fp32_predictions = fp32_model(images).argmax(dim=1)
            int8_predictions = int8_model(images).argmax(dim=1)

            fp32_correct += (fp32_predictions == targets).sum().item()
            int8_correct += (int8_predictions == targets).sum().item()
            total += targets.numel()

    if total != expected_total:
        raise RuntimeError(
            f"평가된 이미지가 {total:,}장입니다. 마지막 배치까지 처리됐는지 확인해 주세요."
        )

    fp32_accuracy = 100 * fp32_correct / total
    int8_accuracy = 100 * int8_correct / total
    print(f"m1_1 FP32 | Top-1 {fp32_accuracy:.2f}% | 정답 {fp32_correct:,}/{total:,}장")
    print(f"m1_5 INT8 | Top-1 {int8_accuracy:.2f}% | 정답 {int8_correct:,}/{total:,}장")
    print(
        f"INT8 − FP32 | 정확도 {int8_accuracy - fp32_accuracy:+.2f}%p"
        f" | 정답 수 {int8_correct - fp32_correct:+,}장"
    )


if __name__ == "__main__":
    main()