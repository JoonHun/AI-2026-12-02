# Qwen3.8-Flash-Next Setup — AI TOP Atom (DGX Spark, GB10)

## 1. 모델 선택

NVIDIA 공식 checkpoint 중 DGX Spark 128GB에 맞는 버전 선택.

- `nvidia/Qwen3.8-Flash-Next-NVFP4` — B200/B300 8 GPU, ~180GB, TP8 필요
- **`nvidia/Qwen3.8-Flash-Next-FP4-Local`** — DGX Spark, ~96 GiB, PLE offload, 1M FP8 KV

`NVFP4`는 8-way TP 필요 → GB10 단일 유니티 불가. **FP4-Local** 사용.

### 출처

- [Hugging Face](https://huggingface.co/nvidia/Qwen3.8-Flash-Next-FP4-Local)
- [NVIDIA Build — DGX Spark 128GB](https://build.nvidia.com/spark/vllm/intermediate)
  - Step 4 "Choose a model and download its files"에서 확인:
    - `docker pull eugr/spark-vllm-b12x:nightly-20261015`
    - `hf download nvidia/Qwen3.8-Flash-Next-FP4-Local`
- NVIDIA 공식 playbook 스크립트 (GitHub)
  - [sync-vllm-spark-128gb-qwen38-flash-next.sh](https://raw.githubusercontent.com/NVIDIA/dgx-spark-playbooks/refs/heads/main/nvidia/playbook-vllm/assets/sync-vllm-spark-128gb-qwen38-flash-next.sh)
- [NVIDIA Local AI Inference Recipes](https://nvidia.github.io/local-ai-inference-recipes/hardware/dgx-spark/index.html)

### 모델 스펙

- 아키텍처: Hybrid Attention (Gated DeltaNet + Qwen Sparse Attention), MoE
- 파라미터: 125B total / 6B active, 51B n-gram embedding, 4B MTP
- 컨텍스트: 262K native, 1M extensible (YaRN)
- 정밀도: FP4 QAD 1.0 (nvidia-modelopt v0.47.0)
- KV Cache: FP8
- 벤치마크 (DGX Spark, 단일 GB10):
  - Load 331s, Weights 72.1 GiB, KV 479K tokens
  - Decode 1 user: 32.8 tok/s, TTFT 190ms
  - Decode 4 users (total): 77.9 tok/s
  - Tool calling / JSON: 20/20, Vision: works, Long-context: 14/14

## 2. 다운로드

```bash
# HF 토큰 설정 (미설정시)
export HF_TOKEN="hf_xxx..."

# 모델 다운로드 (~96 GiB)
hf download nvidia/Qwen3.8-Flash-Next-FP4-Local

# 컨테이너 pull
docker pull eugr/spark-vllm-b12x:nightly-20261015
```

`HF_TOKEN` 필수. 96GiB라 네트워크 속도 따라 수 시간 소요.

## 3. 런칭 스크립트

### 파일: `/home/joons/scripts/sync-vllm-spark-128gb-qwen38-flash-next.sh`

NVIDIA 공식 playbook 스크립트를 기준으로, 기존 스키마에 맞게 수정.

### 공식 vs 저장본 차이

- `PORT`: 8000 → **8103** (기존 8100/8101/8102 뒤에)
- `--host`: 127.0.0.1 → **0.0.0.0** (LAN 직접 접근 + 기존 스크립트 통일)
- 나머지 전부 동일 (이미지, env, vLLM flags, model)

### 스크립트 내용

```bash
#!/usr/bin/env bash
set -euo pipefail

NAME="vllm-spark-128gb-qwen38-flash-next"
PORT=8103
HF_CACHE_DIR="${HF_HOME:-$HOME/.cache/huggingface}"

mkdir -p "${HF_CACHE_DIR}" "$HOME/.cache/vllm" \
  "$HOME/.cache/flashinfer" "$HOME/.triton" "$HOME/.cache/b12x"

docker rm -f "${NAME}" >/dev/null 2>&1 || true

docker run -d \
  --name "${NAME}" \
  --gpus all \
  --ipc host \
  --network host \
  --shm-size=16g \
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  --security-opt seccomp=unconfined \
  --security-opt apparmor=unconfined \
  --entrypoint "" \
  -e "HF_TOKEN=${HF_TOKEN:-}" \
  -v "${HF_CACHE_DIR}:/root/.cache/huggingface" \
  -v "$HOME/.cache/vllm:/root/.cache/vllm" \
  -v "$HOME/.cache/flashinfer:/root/.cache/flashinfer" \
  -v "$HOME/.triton:/root/.triton" \
  -v "$HOME/.cache/b12x:/root/.cache/b12x" \
  -e VLLM_PLE_TABLE_MEMORY=disk \
  -e B12X_DISK_BACKEND=io_uring \
  -e CUTE_DSL_ARCH=sm_121a \
  -e SAFETENSORS_FAST_GPU=1 \
  -e VLLM_WORKER_MULTIPROC_METHOD=spawn \
  -e VLLM_SSM_CONV_STATE_LAYOUT=DS \
  -e VLLM_USE_AOT_COMPILE=1 \
  -e VLLM_USE_MEGA_AOT_ARTIFACT=1 \
  -e VLLM_USE_V2_MODEL_RUNNER=1 \
  -e B12X_POLICY_MODE=auto \
  -e VLLM_MXFP8_LM_HEAD=1 \
  -e VLLM_B12X_MOE_FP4_LAYER_MAX_INPUT_SCALE=w13 \
  -e VLLM_B12X_MOE_FP4_FORCE_A16=1 \
  -e B12X_W4A16_A4_PREFILL=1 \
  eugr/spark-vllm-b12x:nightly-20261015 \
  vllm serve nvidia/Qwen3.8-Flash-Next-FP4-Local \
    --host 0.0.0.0 \
    --port "${PORT}" \
    --tensor-parallel-size 1 \
    --pipeline-parallel-size 1 \
    --mamba-cache-mode align \
    --enable-prefix-caching \
    --enable-chunked-prefill \
    --dtype bfloat16 \
    --kv-cache-dtype fp8 \
    --quantization modelopt_mixed \
    --block-size 16 \
    --load-format b12x \
    --max-model-len 262144 \
    --max-num-seqs 8 \
    --max-num-batched-tokens 4096 \
    --speculative-config \
      '{"method":"mtp","num_speculative_tokens":4}' \
    --gdn-decode-kernel b12x \
    --linear-backend b12x \
    --moe-backend b12x \
    --no-enable-flashinfer-autotune \
    --mm-encoder-tp-mode data \
    --reasoning-parser qwen3 \
    --tool-call-parser qwen3_xml \
    --enable-auto-tool-choice \
    --compilation-config \
      '{"pass_config":{"fuse_act_quant":true}}' \
    --gpu-memory-utilization 0.8

docker wait "${CONTAINER_ID}" > "${STATUS_FILE}" &
...
exit "${STATUS}"
```

권한: `chmod +x`

> **스크립트 동작 주의 (실측)**: 저장본은 `docker run -d` 뒤에 `docker wait`를
> 백그라운드로 띄우고 **exit 코드가 나올 때까지 포그라운드로 블로킹**한다.
> 따라서 wake proxy는 이 스크립트를 `Popen(bash)` 백그라운드로만 실행해야 하고,
> NVIDIA Sync 앱처럼 스크립트 종료를 기다리는 경로는 종료 시 `docker rm`으로
> 컨테이너를 지워버린다(wake proxy는 `docker start`를 쓰므로 영향 없음).
> `restart` 정책은 `no` — 재부팅 후 자동 기동 안 됨(Desktop 접속 시 wake).

## 4. Hermes config 수정

### 파일: `/home/joons/.hermes/config.yaml`

### 4-1. `model.` 기본 설정

```yaml
model:
  default: "nvidia/Qwen3.8-27B-NVFP4"
  provider: joons
  base_url: http://192.168.219.115:8000/v1
  api_mode: chat_completions
```

역할: 기본 모델 + provider 라우팅. `provider: joons`이 `providers.joons` 항목을 참조.

### 4-2. `model.aliases` 추가

```yaml
  aliases:
    "Qwen3.8-27B-NVFP4":
      model: nvidia/Qwen3.8-27B-NVFP4
      provider: custom
      base_url: "http://localhost:8000/v1"
    "Qwen3.8-27B-FP8":
      model: Qwen/Qwen3.8-27B-FP8
      provider: custom
      base_url: "http://localhost:8001/v1"
    "gemma-4-E4B-it":
      model: google/gemma-4-E4B-it
      provider: custom
      base_url: "http://localhost:8002/v1"
    "Qwen3.8-Flash-Next-FP4-Local":
      model: nvidia/Qwen3.8-Flash-Next-FP4-Local
      provider: custom
      base_url: "http://localhost:8003/v1"
```

역할: `/model <alias>` 입력 시 provider=custom, base_url로 라우팅.

### 4-3. `providers:` 개별 4개 등록 (2026-12-05)

```yaml
providers:
  joons:
    name: NVFP4
    base_url: http://192.168.219.115:8000/v1
    model: nvidia/Qwen3.8-27B-NVFP4
    discover_models: true
    api_key: ${HERMES_PROVIDER_JOONS_..._API_KEY}
  joons-fp8:
    name: FP8
    base_url: http://localhost:8001/v1
    model: Qwen/Qwen3.8-27B-FP8
    discover_models: true
    api_key: ${HERMES_PROVIDER_JOONS_FP8_..._API_KEY}
  joons-gemma:
    name: Gemma4
    base_url: http://localhost:8002/v1
    model: google/gemma-4-E4B-it
    discover_models: true
    api_key: ${HERMES_PROVIDER_JOONS_GEMMA_..._API_KEY}
  joons-flash:
    name: Flash
    base_url: http://localhost:8003/v1
    model: nvidia/Qwen3.8-Flash-Next-FP4-Local
    discover_models: true
    api_key: ${HERMES_PROVIDER_JOONS_FLASH_..._API_KEY}
```

- **각 모델 = 개별 provider**: Desktop model picker가 provider 단위별로 모델 표시
  (단일 `providers.custom` + `models:` 리스트 방식은 Desktop에서 1개만 보임)
- `api_key`: vLLM은 auth 없으므로 placeholder(`not-needed`).
  Hermes custom provider 필수 필드 — 없으면 "no resolvable api_key" 경고 + picker 미노출
- 실제 값은 `~/.hermes/.env`에 저장
- `discover_models: true` → `/v1/models` 프로브로 모델명 자동 감지
- config 변경 후 `sudo systemctl restart hermes-serve.service` 필요

### Picker 작동 원리

```
Desktop picker 열림
  → model.options RPC
    → build_model_options_payload()
      → providers: 섹션의 각 entry를 개별 provider로 표시
        → discover_models: true → /v1/models 프로브
        → api_key 없으면 provider 행이 picker에서 제외
```

## 5. vLLM Wake Proxy config 수정

### 파일: `/home/joons/Project/02_vllm-wake-proxy/config.yaml`

```yaml
  - port: 8003
    backend_port: 8103
    label: qwen3.8-flash-next
    container: vllm-spark-128gb-qwen38-flash-next
    launch: ~/scripts/sync-vllm-spark-128gb-qwen38-flash-next.sh
```

역할: 8003 포트 오픈, 첫 클라이언트 bytes 시 컨테이너 자동 로딩.

> **2026-12-06 수정 반영 (Fix 7·8·9)** — 새 모델 등록 시 이 4개 키 외에 추가 코드 없음
> (config 항목만으로 백오프/로그/probe 차단 전부 자동 적용):
> - 백엔드 down 시 **GET/HEAD probe는 wake하지 않고 즉시 503** (`probe DROPPED` 로그).
>   wake는 POST 등 실트래픽만 가능 — Desktop/gateway의 `/v1/models` probe가
>   원치 않는 모델을 깨우던 사고의 근원 차단 (`test_probe_never_wakes.py`).
> - 같은 컨테이너가 3회 연속 engine death(Exit(1))하면 600초 wake 거부
>   (`state/backoff_<container>.json`, monitor `/api/start`가 마커 삭제 → 수동 우선).
> - 모든 wake는 `wake.log`에 `WAKE request from <IP>: <method path> [Host:]` 기록.
> 상세: `/home/joons/Project/01_setup/2026-12-05_model_wake_fixes.md` §5~§7.

## 6. vLLM Monitor config 수정

### 파일: `/home/joons/Project/03_vllm-monitor/config.yaml`

```yaml
  - port: 8003
    backend_port: 8103
    label: qwen3.8-flash-next
    model: nvidia/Qwen3.8-Flash-Next-FP4-Local
    container: vllm-spark-128gb-qwen38-flash-next
    launch: ~/scripts/sync-vllm-spark-128gb-qwen38-flash-next.sh
```

역할: 웹 대시보드(5002)에 8003 서버 표시, 수동 Load/Unload.

> **R&R (2026-12-06 확정)**: monitor는 **`backend_port`(127.0.0.1:81xx)만 probe**한다
> (llama-monitor §9 함정 — 프론트 포트를 probe하면 wake proxy를 깨운다).
> 자동 로딩 없음(`auto_load: False`), 로딩 트리거는 wake proxy 전용.
> `speed_test`는 서버측 수동 트리거(config 키). `/api/start` 클릭 시 wake proxy의
> dead-model 백오프 마커를 함께 삭제(수동 동작 항상 우선).

## 7. 서비스 재시작

1. `sudo systemctl restart hermes-serve.service`
   - 확인: `systemctl is-active hermes-serve.service` → active
2. `sudo systemctl restart vllm-wake-proxy.service`
   - 확인: `ss -tlnp | grep :8003` → 0.0.0.0:8003 LISTEN
3. `sudo systemctl restart vllm-monitor.service`
   - 확인: `systemctl is-active vllm-monitor.service` → active

## 8. 포트 매핑 정리

- 8000 → 8100 — nvidia/Qwen3.8-27B-NVFP4 (상시)
- 8001 → 8102 — Qwen/Qwen3.8-27B-FP8 (on-demand)
- 8002 → 8101 — google/gemma-4-E4B-it (on-demand, coexist)
- **8003 → 8103 — nvidia/Qwen3.8-Flash-Next-FP4-Local (on-demand, 신규)**

## 9. 새 모델 등록 체크리스트 (flash-next 사례 일반화, 2026-12-06)

새 모델 1종을 추가할 때 실제로 만지는 지점은 이 5곳뿐이다 (코드 수정 불요):

1. **launch 스크립트** `~/scripts/sync-vllm-spark-128gb-<name>.sh`
   - NVIDIA playbook 기준 + `PORT=<백엔드 81xx>` + `--host 0.0.0.0`
   - GPU 메모리 합산 주의: 동시 상주 모델들의 `--gpu-memory-utilization` 합이
     ~0.8을 넘으면 두 번째 모델이 `Free memory ... less than desired`로 Exit(1)
     (fp8 0.54 / 27b 0.47 / gemma 0.2 / flash 0.8 — flash 상주 중엔 나머지 단독만)
   - tool-call 사용하는 모델이면 `--enable-auto-tool-choice --tool-call-parser <parser>`
     누락 시 채팅 HTTP 400 (gemma 사고, Fix 4)
2. **wake proxy** `02_vllm-wake-proxy/config.yaml` → `servers:` 항목 1개
   (`port` 프론트 / `backend_port` 실제 bind — 두 값 절대 혼동 금지)
3. **monitor** `03_vllm-monitor/config.yaml` → 동일 구조 + `model:` 키 1개
4. **Hermes** `~/.hermes/config.yaml` → `model.aliases` 1개 + `providers.<name>` 1개
   (Desktop picker는 provider 단위로 노출하므로 **provider 1개 = 모델 1개**,
   `api_key` placeholder 필수 — 없으면 picker 미노출)
5. **서비스 재시작** (수동, polkit): `hermes-serve` → `vllm-wake-proxy` → `vllm-monitor`
   순. 게이트웨이 재시작은 현재 연결된 Desktop 세션을 끊는다(사용자 인지 필요).

검증 순서 (flash-next 때 통과한 것):
```bash
bash ~/scripts/sync-vllm-spark-128gb-<name>.sh &        # 기동 확인
curl -s localhost:<프론트포트>/v1/models                  # Up 시 200
curl -s -o /dev/null -m 3 localhost:<정지된다른포트>/v1/models   # 503 (probe never-wake)
journalctl --since "-2 min" | grep "Started docker-"      # launch 1건만
```

## 10. 참고

- `/home/joons/Project/02_vLLM_monitering_back` — 백업 본, 수정 불가
- `02_vllm-wake-proxy` = wake proxy (자동 로딩 트리거)
- `03_vllm-monitor` = 웹 대시보드 (수동 Load/Unload, 5002)
- 두 폴더의 config.yaml 모두 8003 항목 추가 필요 (서로 다른 R&R)
- NVIDIA Sync 앱 사용 안 함 — 수동 스크립트 기반
