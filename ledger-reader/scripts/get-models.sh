#!/usr/bin/env bash
# 빠른 읽기 모델을 Hugging Face에서 받아 해시를 확인한다. 버전은 커밋으로 고정했다.
set -euo pipefail
dir="${LEDGER_MODELS:-$(dirname "$0")/../models}"
hub=https://huggingface.co
reader=$hub/Rebeccaaaaaaaa/korean-handwriting-rec/resolve/5daa70e3889a5bc4a6294ca47c584d387d00b654
finder=$hub/PaddlePaddle/PP-OCRv5_mobile_det_onnx/resolve/e6f4fa85f00e168c862bc462aebca69eef9b3d3d
mkdir -p "$dir"
cd "$dir"
get() {
  if ! echo "$3  $1" | sha256sum --check --status 2>/dev/null; then
    curl --fail --location --progress-bar --output "$1.part" "$2"
    echo "$3  $1.part" | sha256sum --check --quiet
    mv "$1.part" "$1"
  fi
  echo "준비됨: $1"
}
get find.onnx "$finder/inference.onnx" a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d
get read.onnx "$reader/inference.onnx" 30b50029ba534c22ee34b4a250f7cd79b6a74ff1439e6487835520710fbb314b
get letters.txt "$reader/model/ppocrv5_korean_dict.txt" 94fc752de57272187764adaee70f02370ab6567feb9ea8ca0a03270835c707b1

# GPU 연산 라이브러리 cuDNN 9 (CUDA 12용). 내려받기 544MB, 푼 크기는 약 1GB.
cudnn=https://files.pythonhosted.org/packages/2a/78/4535c9c7f859a64781e43c969a3a7e84c54634e319a996d43ef32ce46f83/nvidia_cudnn_cu12-9.5.1.17-py3-none-manylinux_2_28_x86_64.whl
if [ ! -f cudnn/libcudnn.so.9 ]; then
  get cudnn.whl "$cudnn" 30ac3869f6db17d170e0e556dd6cc5eee02647abc31ca856634d5a40f82c15b2
  mkdir -p cudnn.part
  unzip -qoj cudnn.whl 'nvidia/cudnn/lib/*.so.9' -d cudnn.part
  mv cudnn.part cudnn
  rm cudnn.whl
fi
echo "준비됨: cudnn"
