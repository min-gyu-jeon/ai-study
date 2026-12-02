import argparse

from torch import nn
from torch.nn.utils.fusion import fuse_conv_bn_eval
from torchvision.models.resnet import Bottleneck

from common.accuracy_utils import evaluate_model_top1, load_validation
from common.benchmark_utils import load_fp32_resnet50, print_model_info, run_benchmark


def fuse_resnet_conv_bn(model):
    # 추론 시 고정된 BatchNorm 계산을 앞 합성곱에 반영합니다.
    model.conv1 = fuse_conv_bn_eval(model.conv1, model.bn1)
    model.bn1 = nn.Identity()

    blocks = [module for module in model.modules() if isinstance(module, Bottleneck)]
    for block in blocks:
        block.conv1 = fuse_conv_bn_eval(block.conv1, block.bn1)
        block.conv2 = fuse_conv_bn_eval(block.conv2, block.bn2)
        block.conv3 = fuse_conv_bn_eval(block.conv3, block.bn3)
        block.bn1 = nn.Identity()
        block.bn2 = nn.Identity()
        block.bn3 = nn.Identity()

        # 크기를 맞추는 지름길에도 합성곱과 BatchNorm이 연달아 있습니다.
        if block.downsample is not None:
            block.downsample[0] = fuse_conv_bn_eval(block.downsample[0], block.downsample[1])
            block.downsample[1] = nn.Identity()


def main():
    parser = argparse.ArgumentParser(description="ResNet-50의 Conv–BatchNorm 합치기 효과를 비교합니다.")
    parser.add_argument("--fuse", action="store_true", help="합성곱과 BatchNorm을 합칩니다.")
    parser.add_argument("--accuracy-batch", type=int, choices=(1, 8), help="Top-1 평가 배치를 지정합니다.")
    args = parser.parse_args()

    # 공통 로더가 모델을 eval 모드로 불러오므로 저장된 BatchNorm 통계를 사용할 수 있습니다.
    model = load_fp32_resnet50()
    if args.fuse:
        fuse_resnet_conv_bn(model)

    print_model_info(model)
    print(f"Conv–BatchNorm 합치기: {'적용' if args.fuse else '미적용'}")

    if args.accuracy_batch is None:
        run_benchmark(model)
        return

    validation = load_validation()
    if len(validation) != 3925:
        raise RuntimeError(f"Imagenette 검증 이미지가 {len(validation):,}장입니다. 3,925장이 필요합니다.")

    total, correct = evaluate_model_top1(model, validation, batch_size=args.accuracy_batch)
    print(f"배치 {args.accuracy_batch} | Top-1 정확도 {100 * correct / total:.2f}% ({correct:,}/{total:,}장)")


if __name__ == "__main__":
    main()