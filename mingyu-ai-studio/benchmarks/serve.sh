#!/usr/bin/env bash
set -eu
case "$1" in
  gemma) alias_name=gemma4:31b; digest=cd20f2b3f2e30239023189c04e65754b0cc7c38959665ac727461ee470df16cf ;;
  exa) alias_name=exaone4:32b; digest=738060fec3193ccbd4615b1ac7e6404805af25c0f627093d89cf04a099dfdde8 ;;
  *) exit 2 ;;
esac
docker run --rm -d --name mingyu-bench-"$1" --gpus all \
  -p 127.0.0.1:11444:8080 -v mingyu-chat-models:/models:ro -v mingyu-speed-compat:/compat:ro \
  -e LD_LIBRARY_PATH=/compat:/usr/lib/ollama/cuda_v12:/usr/lib/ollama:/usr/local/nvidia/lib64 \
  -e GGML_BACKEND_PATH=/usr/lib/ollama/cuda_v12/libggml-cuda.so \
  --entrypoint /usr/lib/ollama/llama-server ollama/ollama:0.40.21 \
  --model "/models/models/blobs/sha256-$digest" --alias "$alias_name" \
  --host 0.0.0.0 --port 8080 -ngl 99 -c 16384 -np 1 --reasoning off --no-webui
