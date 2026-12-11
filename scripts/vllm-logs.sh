#!/bin/bash
# vllm-logs.sh — vLLM 모델 로그 확인 (터미널용)
#
# 사용법:
#   ~/scripts/vllm-logs.sh nvfp4      # NVFP4 (8000) 로그
#   ~/scripts/vllm-logs.sh fp8        # FP8   (8001) 로그
#   ~/scripts/vllm-logs.sh gemma4     # gemma4 (8002) 로그
#   ~/scripts/vllm-logs.sh flashnext  # flashnext (8003) 로그
#   ~/scripts/vllm-logs.sh qwen4      # qwen4 (8004) 로그

set -euo pipefail

# 컨테이너 이름
C_NVFP4=vllm-spark-128gb-qwen38-27b
C_FP8=vllm-spark-128gb-qwen38-fp8
C_GEMMA4=vllm-spark-128gb-gemma4-e4b
C_FLASHNEXT=vllm-spark-128gb-qwen38-flash-next
C_QWEN4=vllm-spark-128gb-qwen4-35b

# 표시 이름
N_NVFP4="NVFP4    "
N_FP8="FP8      "
N_GEMMA4="gemma4   "
N_FLASHNEXT="flashnext"
N_QWEN4="qwen4    "

# 공개 포트
P_NVFP4=8000
P_FP8=8001
P_GEMMA4=8002
P_FLASHNEXT=8003
P_QWEN4=8004

# 백엔드 포트
B_NVFP4=8000
B_FP8=8102
B_GEMMA4=8101
B_FLASHNEXT=8103
B_QWEN4=8104

cmd=${1:-}

# 컨테이너가 docker层面에서 running인지 확인
is_up() { docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -q true; }

# 상태 테이블 출력 (load-vllm.sh와 동일)
print_status() {
  printf "  %-14s  %-8s  %-42s  %s\n" "Status" "Name" "Container" "port"
  echo "  ----------------------------------------------------------------------------"
  local entries=(
    "${C_NVFP4}:${P_NVFP4}:${B_NVFP4}:${N_NVFP4}"
    "${C_FP8}:${P_FP8}:${B_FP8}:${N_FP8}"
    "${C_GEMMA4}:${P_GEMMA4}:${B_GEMMA4}:${N_GEMMA4}"
    "${C_FLASHNEXT}:${P_FLASHNEXT}:${B_FLASHNEXT}:${N_FLASHNEXT}"
    "${C_QWEN4}:${P_QWEN4}:${B_QWEN4}:${N_QWEN4}"
  )
  for entry in "${entries[@]}"; do
    local c p b name
    IFS=: read -r c p b name <<< "$entry"
    if is_up "$c"; then
      local code
      code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://localhost:${b}/health" 2>/dev/null || echo 000)
      if [ "$code" = "200" ]; then
        state="[Up]  Loaded"
      else
        state="[Up]  Loading"
      fi
    else
      state="[Down]"
    fi
    printf "  %-14s  %-8s  %-42s  %s\n" "$state" "$name" "$c" "$p"
  done
}

if [ -z "$cmd" ]; then
  echo "Usage: $(basename $0) {nvfp4|fp8|gemma4|flashnext|qwen4}"
  echo
  print_status
  exit 1
fi

case "$cmd" in
  nvfp4)
    docker logs --tail 50 --follow "$C_NVFP4"
    ;;
  fp8)
    docker logs --tail 50 --follow "$C_FP8"
    ;;
  gemma4)
    docker logs --tail 50 --follow "$C_GEMMA4"
    ;;
  flashnext)
    docker logs --tail 50 --follow "$C_FLASHNEXT"
    ;;
  qwen4)
    docker logs --tail 50 --follow "$C_QWEN4"
    ;;
  *)
    echo "Usage: $(basename $0) {nvfp4|fp8|gemma4|flashnext|qwen4}"
    exit 1
    ;;
esac