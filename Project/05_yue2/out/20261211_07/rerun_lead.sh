#!/usr/bin/env bash
# 07 리드 재전사 전체 재생성 파이프라인 (검증 가능한 것만 반영)
set -e
cd "$(dirname "$0")"
FF=~/.hermes/tools/ffmpeg-9.0.1-linux-arm64/bin/ffmpeg
BP=~/Project/05_yue2/.venv-pipe/bin/basic-pitch
PY=~/Project/05_yue2/.venv-pipe/bin/python
GP=~/Project/05_yue2/.venv/bin/python

# 1) 믹스 raw 20초 청크 전사 (결손 탐지 소스)
for i in $(seq 0 12); do ss=$((i*20)); mkdir -p bp_raw/raw_$ss
  $FF -y -v error -ss $ss -t 20 -i gaseum_full.wav raw_$ss.wav
  CUDA_VISIBLE_DEVICES="" $BP --model-serialization onnx --save-midi bp_raw/raw_$ss raw_$ss.wav >/dev/null 2>&1
done
# 2) 결손 탐지 (YIN+고음에너지 게이트)
$PY lead_gap.py
# 3) 리드/리듬 분리 + YIN 결손 강제 주입
$PY transcribe_v2c.py
# 3b) 리듬으로 강등된 솔로 라인 회수 (기타 스템 YIN 검증)
$PY lead_fix_final.py
# 4) GP5 작성 + 왕복 검증
$GP make_gp5_live.py
