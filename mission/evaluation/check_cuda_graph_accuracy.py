# 새 파일: evaluation/check_cuda_graph_accuracy.py
import argparse

import torch
from torch import nn

from benchmarks.check_batch1_cuda_graph import capture_forward
from common.accuracy_utils import evaluate_model_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info


class CUDAGraphModel(nn.Module):
    def __init__(self, model):
        super().__init__()
        # 기존 평가 함수가 모델 가중치에서 GPU 장치를 확인할 수 있게 등록합니다.
        self.model = model
        self.replay = capture_forward(model)

    def forward(self, images):
        # 기존 캡처 함수가 매번 새 이미지를 복사한 뒤 Graph를 실행합니다.
        return self.replay(images)


def main():
    parser = argparse.ArgumentParser(
        description="Imagenette에서 배치 1 CUDA Graph 적용 전후의 Top-1을 비교합니다."
    )
    parser.add_argument("--cuda-graph", action="store_true", help="CUDA Graph를 적용합니다.")
    args = parser.parse_args()

    # 두 실행 모두 m1_1의 FP32 설정을 사용하고 CUDA Graph 적용 여부만 바꿉니다.
    torch.backends.cudnn.benchmark = False
    model = load_fp32_resnet50()
    print_model_info(model)
    if args.cuda_graph:
        model = CUDAGraphModel(model).eval()

    # 기존 전처리와 라벨 매핑으로 같은 검증 이미지 전체를 한 장씩 평가합니다.
    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(
            f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다."
        )

    total, correct = evaluate_model_top1(model, validation, batch_size=1)
    print("검증 데이터: Imagenette 320px val | 배치 1")
    print(f"Top-1 정답: {correct:,}/{total:,}장")
    print(f"Top-1 정확도: {100 * correct / total:.2f}%")


if __name__ == "__main__":
    main()