import torch
from torch import nn
from torchvision.models.resnet import Bottleneck


def _conv_with_sliced_weights(original, weight):
    # 잘라낸 가중치 크기에 맞춰 레이어를 재구성해 실제 합성곱 채널 수를 줄입니다.
    conv = nn.Conv2d(
        in_channels=weight.shape[1],
        out_channels=weight.shape[0],
        kernel_size=original.kernel_size,
        stride=original.stride,
        padding=original.padding,
        dilation=original.dilation,
        bias=False,
        device=weight.device,
        dtype=weight.dtype,
    )
    conv.weight.copy_(weight)
    return conv


def _prune_bottleneck(block):
    # L2 노름이 큰 conv1 필터 75%를 고르고, 연결된 레이어에 같은 순서를 적용합니다.
    channel_scores = block.conv1.weight.flatten(1).norm(p=2, dim=1)
    keep_count = block.conv1.out_channels * 3 // 4
    keep = channel_scores.topk(keep_count).indices.sort().values

    # 남은 채널의 BatchNorm 파라미터와 통계를 복사해 기존 추론 동작을 보존합니다.
    old_bn = block.bn1
    new_bn = nn.BatchNorm2d(
        keep_count,
        eps=old_bn.eps,
        momentum=old_bn.momentum,
        device=old_bn.weight.device,
        dtype=old_bn.weight.dtype,
    )
    new_bn.weight.copy_(old_bn.weight[keep])
    new_bn.bias.copy_(old_bn.bias[keep])
    new_bn.running_mean.copy_(old_bn.running_mean[keep])
    new_bn.running_var.copy_(old_bn.running_var[keep])
    new_bn.num_batches_tracked.copy_(old_bn.num_batches_tracked)

    # conv1 출력과 conv2 입력만 같은 인덱스로 줄여 잔차 연결의 출력 크기를 유지합니다.
    block.conv1 = _conv_with_sliced_weights(block.conv1, block.conv1.weight[keep])
    block.bn1 = new_bn
    block.conv2 = _conv_with_sliced_weights(block.conv2, block.conv2.weight[:, keep])


@torch.no_grad()
def prune_resnet50(model):
    """ResNet-50에 프루닝을 적용하고 적용 전후 파라미터 수를 반환합니다."""
    before = sum(parameter.numel() for parameter in model.parameters())
    blocks = [module for module in model.modules() if isinstance(module, Bottleneck)]
    for block in blocks:
        _prune_bottleneck(block)

    # 새로 생성한 BatchNorm도 추론 시 복사한 통계를 사용하도록 설정합니다.
    model.eval()
    after = sum(parameter.numel() for parameter in model.parameters())
    return before, after
