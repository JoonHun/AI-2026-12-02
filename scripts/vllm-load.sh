#!/bin/bash
# load-vllm.sh — vLLM 모델 수동 로딩 (터미널용)
#
# 사용법:
#   ~/scripts/load-vllm.sh nvfp4    # NVFP4 (8000) load
#   ~/scripts/load-vllm.sh fp8      # FP8   (8001) load
#   ~/scripts/load-vllm.sh gemma4   # gemma4 (8002) load
#   ~/scripts/load-vllm.sh status   # 현재 상태 확인
#
# 포트 구조 (2026-12-04 분리 이후):
#   공개 포트 (wake proxy 점유, 클라이언트 접속용):
#     8000 → NVFP4,  8001 → FP8,  8002 → gemma4
#   백엔드 포트 (vLLM 직접 바인딩, 0.0.0.0, 프로브용):
#     8100 → NVFP4,  8102 → FP8,  8101 → gemma4
#
#   로딩 상태 확인은 백엔드 포트를 probe한다.
#   공개 포트(8000/8001/8002)는 wake proxy가 로딩 중일 때 503을
#   반환하므로 "로딩 중"과 "다운"을 구분할 수 없다.
#   백엔드 포트(8100/8102/8101)는 vLLM이 직접 응답하므로
#   200 = 로딩 완료, 연결 불가 = 로딩 중 또는 다운.
#
# 자동 로딩은 vllm-wake-proxy.service가 담당한다.
# 이 스크립트는 수동 로딩/상태 확인용이다.

set -euo pipefail

# 컨테이너 이름
C_NVFP4=vllm-spark-128gb-qwen38-27b
C_FP8=vllm-spark-128gb-qwen38-fp8
C_GEMMA4=vllm-spark-128gb-gemma4-e4b
C_FLASHNEXT=vllm-spark-128gb-qwen38-flash-next
C_QWEN4=vllm-spark-128gb-qwen4-35b

# 표시 이름 (정렬용)
N_NVFP4="NVFP4    "
N_FP8="FP8      "
N_GEMMA4="gemma4   "
N_FLASHNEXT="flashnext"
N_QWEN4="qwen4    "

# 공개 포트 (wake proxy, 클라이언트 접속 포트)
P_NVFP4=8000
P_FP8=8001
P_GEMMA4=8002
P_FLASHNEXT=8003
P_QWEN4=8004

# 백엔드 포트 (vLLM 직접 바인딩, 0.0.0.0) — 로딩 상태 probe용
# 주의: FP8=8102, gemma4=8101 (8101이 gemma4 전용 예약 포트)
# NVFP4(8000)는 현재 vLLM이 직접 8000에 바인딩 중 (레거시 컨테이너)
# — 8000 wake proxy는 passive 상태. 모델 재로딩 시 스크립트 PORT=8100 적용.
B_NVFP4=8000
B_FP8=8102
B_GEMMA4=8101
B_FLASHNEXT=8103
B_QWEN4=8104

SCRIPTS=~/scripts

# 컨테이너가 docker层面에서 running인지 확인
is_up() { docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -q true; }

# vLLM /health 엔드포인트가 200을 반환할 때까지 대기 (최대 15분)
# $1 = 백엔드 포트, $2 = 표시 이름
# 로딩 중 컨테이너가 죽으면 로그 출력 + 컨테이너 제거 후 실패 반환
wait_healthy() {
  local port=$1 label=$2
  echo "  Waiting for ${label} (backend port ${port}) to become healthy ..."
  for i in $(seq 1 900); do
    local code
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://localhost:${port}/health" 2>/dev/null || echo 000)
    if [ "$code" = "200" ]; then
      echo "  ${label} healthy after ${i}s"
      return 0
    fi
    # vLLM이 로딩 중 죽은 경우: 컨테이너 로그 출력 + 제거
    # (죽은 컨테이너를 그대로 두면 wake proxy의 docker-start 폴백이
    #  오래된 launch arg로 실패할 수 있음)
    local running c
    c=$(docker ps -a --filter "name=vllm" --format '{{.Names}}' | grep -m1 -E "27b|fp8|e4b" || true)
    if [ -n "$c" ]; then
      running=$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null || echo false)
      if [ "$running" != "true" ]; then
        echo "  ERROR: container ${c} exited during load — last log lines:"
        docker logs --tail 30 "$c" 2>&1 | sed 's/^/    /'
        docker rm "$c" >/dev/null 2>&1 || true
        return 1
      fi
    fi
    sleep 1
  done
  echo "  ERROR: ${label} did not become healthy in 15 min"
  return 1
}

# 상태 테이블 출력
#   [Up]  Loaded   = 컨테이너 running + /health 200
#   [Up]  Loading  = 컨테이너 running + /health 미응답 (모델 로딩 중)
#   [Down]         = 컨테이너 실행 안 됨
# 포트 표시는 공개 포트(8000/8001/8002), probe는 백엔드 포트(8100/8102/8101)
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

cmd=${1:-}
if [ -z "$cmd" ]; then
  echo "Usage: $(basename $0) {nvfp4|fp8|gemma4|flashnext|qwen4|status}"
  echo
  print_status
  exit 1
fi

case "$cmd" in
  nvfp4)
    if is_up "$C_NVFP4"; then
      echo "${N_NVFP4} (port ${P_NVFP4}) already running."
    else
      echo "Launching ${N_NVFP4} (port ${P_NVFP4}) ..."
      nohup "$SCRIPTS/sync-vllm-spark-128gb-qwen38-27b.sh" > /dev/null 2>&1 &
      wait_healthy "$B_NVFP4" "$N_NVFP4"
    fi
    ;;
  fp8)
    if is_up "$C_FP8"; then
      echo "${N_FP8} (port ${P_FP8}) already running."
    else
      echo "Launching ${N_FP8} (port ${P_FP8}) ..."
      nohup "$SCRIPTS/sync-vllm-spark-128gb-qwen38-fp8.sh" > /dev/null 2>&1 &
      wait_healthy "$B_FP8" "$N_FP8"
    fi
    ;;
  gemma4)
    if is_up "$C_GEMMA4"; then
      echo "${N_GEMMA4} (port ${P_GEMMA4}) already running."
    else
      echo "Launching ${N_GEMMA4} (port ${P_GEMMA4}) ..."
      nohup "$SCRIPTS/sync-vllm-spark-128gb-gemma4-e4b.sh" > /dev/null 2>&1 &
      wait_healthy "$B_GEMMA4" "$N_GEMMA4"
    fi
    ;;
  flashnext)
    if is_up "$C_FLASHNEXT"; then
      echo "${N_FLASHNEXT} (port ${P_FLASHNEXT}) already running."
    else
      echo "Launching ${N_FLASHNEXT} (port ${P_FLASHNEXT}) ..."
      nohup "$SCRIPTS/sync-vllm-spark-128gb-qwen38-flash-next.sh" > /dev/null 2>&1 &
      wait_healthy "$B_FLASHNEXT" "$N_FLASHNEXT"
    fi
    ;;
  qwen4)
    if is_up "$C_QWEN4"; then
      echo "${N_QWEN4} (port ${P_QWEN4}) already running."
    else
      echo "Launching ${N_QWEN4} (port ${P_QWEN4}) ..."
      nohup "$SCRIPTS/sync-vllm-spark-128gb-qwen4-35b.sh" > /dev/null 2>&1 &
      wait_healthy "$B_QWEN4" "$N_QWEN4"
    fi
    ;;
  status)
    print_status
    ;;
  *)
    echo "Usage: $(basename $0) {nvfp4|fp8|gemma4|flashnext|qwen4|status}"
    exit 1
    ;;
esac
