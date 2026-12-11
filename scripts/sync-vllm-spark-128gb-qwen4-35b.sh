#!/usr/bin/env bash
set -euo pipefail

# Recipe: Qwen4-35B-A3B-FP8 on DGX Spark 128GB — vLLM
# Model recipe (serve flags kept identical to it):
#   https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B  (official vLLM recipe, DGX Spark GB10)
#   - FP8 checkpoint: GPU weights 39.7 GB + host n-gram (PLE) table 20.5 GB
#   - Spark notes: NVFP4 KV cache not supported on SM121 -> recipe uses FP8 KV
#   - Merged Korean build (hostkimjang Heretic-MTP-KO-FP8) was tried 12-07 and
#     abandoned on memory: its lm_head merges at BF16 (248320 x 2048 x 2B = 41 GB),
#     pushing GPU-resident weights to 76 GB vs the official 39.7 GB. Measured
#     model+activations needed 105.3 GiB — KV cache starved (crash logs
#     ~/logs/vllm-spark-128gb-qwen4-35b-crash-20261207-23*.log). GPU usable is
#     116.4 GiB, NOT the 121.6 GiB nvidia-smi/free report. Revisit only with
#     the NVFP4 variant (~63 GB) or a patched SM121a NVFP4-KV image.
#     Now serving the OFFICIAL Qwen/Qwen4-35B-A3B-FP8 (39.7 GB) — Hanja slip
#     known and accepted (QwenLM/Qwen4#15), kept as Flash-Next recovery backup.
#   - recipe does NOT set --gpu-memory-utilization (v0.34 extensible KV default);
#     coexistence tuning done later, same policy as other servers
# Script shape: NVIDIA Sync launch-script base
#   (https://raw.githubusercontent.com/NVIDIA/dgx-spark-playbooks/refs/heads/main/nvidia/playbook-vllm/assets/sync-vllm-spark-128gb-qwen38-27b.sh)
# Changes: qwen4-arm64-cu132 image (day-0 Qwen4 build; 'latest'/'v0.34.0' lack Qwen4),
#          --host 0.0.0.0 (LAN direct access for Cherry Studio / mobile),
#          VLLM_ENGINE_READY_TIMEOUT_S=1800 (official Spark note: first start > 600s),
#          --moe-backend marlin (Known: flashinfer_cutlass fails to start with the
#          official FP8 block-scaled checkpoint; GB10 measurement, LowKey88 recipe)
# vLLM binds 0.0.0.0:8104 (LAN direct access);
# vllm-wake-proxy proxies :8004 → :8104 (wake on first bytes)
NAME="vllm-spark-128gb-qwen4-35b"
PORT=8104
HF_CACHE_DIR="${HF_HOME:-$HOME/.cache/huggingface}"
CONTAINER_ID=""
WAITER=""
STATUS_FILE="$(mktemp)"

cleanup() {
  local status=$?
  trap - EXIT
  if [[ -n "${WAITER}" ]]; then
    kill "${WAITER}" >/dev/null 2>&1 || true
    wait "${WAITER}" 2>/dev/null || true
  fi
  if [[ -n "${CONTAINER_ID}" ]]; then
    docker stop "${CONTAINER_ID}" >/dev/null 2>&1 || true
    docker logs --tail 400 "${CONTAINER_ID}" > "${HOME}/logs/${NAME}-crash-$(date +%Y%m%d-%H%M%S).log" 2>&1 || true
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
  -e "HF_TOKEN=${HF_TOKEN:-}" \
  -e "VLLM_ENGINE_READY_TIMEOUT_S=1800" \
  -v "${HF_CACHE_DIR}:/root/.cache/huggingface" \
  vllm/vllm-openai:qwen4-arm64-cu132 \
  --model Qwen/Qwen4-35B-A3B-FP8 \
  --host 0.0.0.0 \
  --port "${PORT}" \
  --gpu-memory-utilization 0.65 \
  --trust-remote-code \
  --enable-prefix-caching \
  --kv-cache-dtype fp8 \
  --attention-config.indexer_kv_dtype fp8 \
  --max-model-len 262144 \
  --max-num-seqs 4 \
  --max-num-batched-tokens 8192 \
  --disable-flashinfer-autotune \
  --moe-backend marlin \
  --enable-auto-tool-choice \
  --tool-call-parser qwen4 \
  --reasoning-parser qwen4 \
  --speculative-config '{"method":"mtp","num_speculative_tokens":3,"index_share_for_mtp_iteration":true}')"

# Keep this script running so the launcher (vllm-wake-proxy) can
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
