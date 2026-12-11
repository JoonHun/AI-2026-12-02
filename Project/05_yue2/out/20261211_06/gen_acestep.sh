#!/usr/bin/env bash
# 가슴만 알죠 — ACE-Step 1.5 리얼 사운드 생성 (config 파일 모드)
set -euo pipefail
cd ~/Project/05_yue2/acestep_repo
export HF_HOME=/home/joons/Project/05_yue2/hf
export HF_HUB_DISABLE_XET=1
export TORCHINDUCTOR_DISABLE=1 TORCH_COMPILE_DISABLE=1
~/Project/05_yue2/.venv-diffrhythm/bin/python cli.py \
  --config ../out/20261211_06/gaseum.toml --backend pt
