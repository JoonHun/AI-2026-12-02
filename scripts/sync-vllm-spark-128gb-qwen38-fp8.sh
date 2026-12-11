#!/usr/bin/env bash
set -euo pipefail

# FP8 variant of Qwen3.8-27B for A/B comparison against the NVFP4 recipe build
# (sync-vllm-spark-128gb-qwen38-27b.sh). No official NVIDIA FP8 recipe for
# dgx-spark exists, so flags follow the NVFP4 recipe minus the nvfp4-specific
# kernel/compilation configs.
# Wake-proxy scheme: vLLM binds 0.0.0.0:8102 (LAN direct access);
# vllm-wake-proxy proxies :8001 → :8102.
# (8101 stays reserved for the gemma4 script.)
# NOTE: 8000 (NVFP4) and 8001 (FP8) are NEVER loaded together — the user runs
# either 8000+8002 or 8001+8002.  Both are tuned to the SAME KV cache size
# (~32 GiB / ~711k tokens at the shared ~46 KiB/token for Qwen3.8-27B) so
# context capacity is identical when swapping.  gemma4 (8002, 0.20) always
# coexists with whichever big model is active.
#   NVFP4: 0.47 × 121.63 = 57.17 GiB budget − 32.75 nonKV → ~24.3 GiB KV
#   FP8:   0.54 × 121.63 = 65.68 GiB budget − 41.13 nonKV → ~24.3 GiB KV  (matched)
#         (FP8 needs the larger fraction: +4.79 GiB weights, +spec draft)
# Pair totals: 0.47+0.20=0.67, 0.54+0.20=0.74 — both fit with headroom.
NAME="vllm-spark-128gb-qwen38-fp8"
PORT=8102
HF_CACHE_DIR="${HF_HOME:-$HOME/.cache/huggingface}"
CONTAINER_ID=""
WAITER=""
STATUS_FILE="$(mktemp)"

cleanup() {
  local status=$?
  trap - EXIT
  if [[ -n "${WAITER}" ]]; then
    kill "${WAITER}" >/dev/null 2>&1 || true
    wait "${WAITER}" >/dev/null 2>&1 || true
  fi
  if [[ -n "${CONTAINER_ID}" ]]; then
    docker stop "${CONTAINER_ID}" >/dev/null 2>&1 || true
    docker rm "${CONTAINER_ID}" >/dev/null 2>&1 || true
  fi
  rm -f "${STATUS_FILE}"
  exit "${status}"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

mkdir -p "${HF_CACHE_DIR}"

docker rm -f "${NAME}" >/dev/null 2>&1 || true

CONTAINER_ID="$(docker run -d \
  --name "${NAME}" \
  --gpus all \
  --ipc host \
  --network host \
  --shm-size=16g \
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  --entrypoint "" \
  -e "HF_TOKEN=${HF_TOKEN:-}" \
  -v "${HF_CACHE_DIR}:/root/.cache/huggingface" \
  nvcr.io/nvidia/vllm:26.10.pre1-py3 \
  vllm serve Qwen/Qwen3.8-27B-FP8 \
    --host 0.0.0.0 \
    --port "${PORT}" \
    --kv-cache-dtype fp8 \
    --max-model-len 262144 \
    --max-num-seqs 8 \
    --async-scheduling \
    --enable-flashinfer-autotune \
    --gpu-memory-utilization 0.54 \
    --speculative-config '{"method":"dflash","model":"z-lab/Qwen3.8-27B-DFlash2","num_speculative_tokens":7,"draft_sample_method":"probabilistic","rejection_sample_method":"standard"}' \
    --reasoning-parser qwen3 \
    --tool-call-parser qwen3_xml \
    --enable-auto-tool-choice)"

# Keep this script running so the launcher (vLLM-monitor wake proxy) can
# observe the container exit.
docker wait "${CONTAINER_ID}" > "${STATUS_FILE}" &
WAITER=$!
wait "${WAITER}"
WAITER=""
STATUS="$(<"${STATUS_FILE}")"
if [[ ! "${STATUS}" =~ ^[0-9]+$ ]]; then
  printf 'Could not read the container exit status.\n' >&2
  exit 1
fi
exit "${STATUS}"
