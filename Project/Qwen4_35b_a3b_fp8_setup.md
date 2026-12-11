# Qwen4-35B-A3B-FP8 Setup — AI TOP Atom (DGX Spark, GB10)

- 작성: 2026-12-06 (진행에 따라 업데이트)
- 목표: vLLM 서빙으로 `Qwen/Qwen4-35B-A3B-FP8` を 8004 포트 등록 (wake proxy 자동 로딩)
- 결정: FP8 체크포인트 / 8004 포트 / NVIDIA Sync 스크립트 형태 / serve 플래그는 공식 레시피 동일
- 기준 문서: `/home/joons/Project/Qwen3.8_flash_next_setup.md` §9 "새 모델 등록 체크리스트" (5곳)

---

## 1. 모델 선택

Qwen4 오픈 웨이트는 현재 **Qwen4-35B-A3B 하나뿐** (2026-12-04 출시, Apache-2.0).
Qwen4-27B / Flash / Plus 미출시, Qwen4-Max는 API 전용.

- **`Qwen/Qwen4-35B-A3B-FP8`** — GPU 상주 39.7 GiB + 호스트 n-gram(PLE) 20.5 GiB, 총 56.1 GiB. **선택**
- `Qwen/Qwen4-35B-A3B` (BF16) — 총 105.9 GiB. GB10 단일 유니티 불가 → 사용 불가
- NVFP4 커뮤니티 계열 (RadixArk 43.7 GiB / local-inference-lab 42.5 GiB) — 대안. decode ~2배 빠름(27→66 tok/s 실측)이나 커뮤니티 양자화 →이번엔 미채택

### 아키텍처 스펙

| 항목 | 값 |
|---|---|
| 총 / 활성 파라미터 | 35B / ~3B (MoE, routed 256 experts top-8 + shared expert) |
| 추가 구성 | N-gram PLE 테이블 20B (호스트 RAM offload), MTP 헤드 2B |
| 어텐션 | Gated DeltaNet 30층(고정 상태) + Qwen Sparse Attention 10층(KV 캐시) — 3:1 하이브리드. 지금의 8003 Flash-Next와 같은 계보 |
| 컨텍스트 | 네이티브 1,048,576 tokens |
| 멀티모달 | Image-Text-to-Text (이미지/비디오 입력) |
| KV 캐시 | 모델이 NVFP4 QAT로 학습됐으나 **SM121(GB10)은 NVFP4 KV 미지원** (`QSA NVFP4 on SM12x requires cake_qsa_nvfp4 kernel sources` 실패) → **FP8 사용** |
| 라이선스 | Apache-2.0 (체크포인트 전부) |
| 참고 벤치 (타인 GB10 실측) | FP8/MTP3 단일 스트림 ~27 tok/s · NVFP4/MTP2+FP8 draft head ~66 tok/s (코딩 ~78). Cold prefill ~5,300–5,900 tok/s |

### 출처 (다중 소스 비교 — 관례)

| 소스 | 내용 | 차이 / 채택 |
|---|---|---|
| NVIDIA 공식 레시피 (`nvidia.github.io/local-ai-inference-recipes`, `build.nvidia.com/spark/vllm/intermediate`) | **Qwen4 미등재.** Qwen 계열은 3.6-27B / 3.6-35B-A3B / 3.8-27B / 3.8-Flash-Next까지. NVIDIA 쪽 유일한 언급은 TensorRT-Edge-LLM 지원 목록 (`model_type: qwen4_moe`) — vLLM과 무관 | 공식 Spark 레시피 부재 → vLLM 공식 + 커뮤니티 병용 |
| vLLM 공식 레시피 `https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B` | DGX Spark(GB10) 항목 있음. FP8 권장, Spark는 FP8 KV, `--gpu-memory-utilization` 미설정(v0.34 extensible KV 기본), 첫 기동 600s 타임아웃 주의 | **serve 플래그 원본 (채택)** |
| vLLM blog `vllm.ai/blog/2026-12-04-qwen4-35b-a3b` | day-0 지원, 이미지 `vllm/vllm-openai:qwen4`. NVFP4 KV는 SM89/90/10x/12x 서포트라고 하나 GB10은 예외(위 kernel 부족) | 이미지 태그 근거 |
| LowKey88 커뮤니티 레시피 `github.com/LowKey88/Qwen4-35B-A3B-NVFP4-DGX-Spark` (GB10 실측) | FP8 비교 데이터: `--moe-backend marlin` 필수(`flashinfer_cutlass`는 128×128 block-scaled FP8 미지원으로 기동 실패), FP8 ckpt는 gpu-util 0.55에서 KV 부족, MTP 3번째 draft acceptance 0.04 | FP8 pitfall 채택 |
| 로컬리 유튜브 (`youtube.com/watch?v=9GWCOn6wR9I`, 12-06) | 한자 혼입 / 생각 루프 / 저비트 품질 / 무겁열 주의 | §6 대응 (upstream으로 검증) |
| GitHub `QwenLM/Qwen4#15` + HF `Qwen/Qwen4-35B-A3B/discussions/45` | 한자 혼입은 모델 자체 버그 확인 (FP8 공식 ckpt + vLLM에서 12/192=6.3%, thinking 시 증가. runtime 아님 — transformers 대비 logprob 일치). LoRA 해결책 제시 | LoRA 채택 근거 |
| vLLM 문서 `docs.vllm.ai/en/latest/features/lora/` | lm_head LoRA는 기본 스킵 → `--enable-lora --lora-target-modules lm_head` 필요. lm_head LoRA 활성 시 `prompt_logprobs` 금지 | 옵션 경로 (기본 OFF) |
| HF LoRA 카드 `LPFchan/Qwen4-35B-A3B-Multilingual-Fix-LoRA` | v2.0 rank-29, 13.85 MiB, PEFT `peft/`. 한국어 45프롬프트 31/45(155자)→0/45. MMLU/GSM8K/MMLU-Pro 무손실(PPL +0.17%) | 채택 |

### 모델 다운로드 링크

| 용도 | 링크 / 명령 |
|---|---|
| 체크포인트 (FP8, 56.1 GiB) | `https://huggingface.co/Qwen/Qwen4-35B-A3B-FP8` |
| 체크포인트 원본 (BF16, 참고용) | `https://huggingface.co/Qwen/Qwen4-35B-A3B` |
| 한자 픽스 LoRA (선택, 13.85 MiB) | `https://huggingface.co/LPFchan/Qwen4-35B-A3B-Multilingual-Fix-LoRA` |
| vLLM 공식 레시피 | `https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B` |
| vLLM day-0 블로그 | `https://vllm.ai/blog/2026-12-04-qwen4-35b-a3b` |
| 커뮤니티 GB10 레시피 | `https://github.com/LowKey88/Qwen4-35B-A3B-NVFP4-DGX-Spark` |
| SGLang GB10 레시피 (교차 확인용) | `https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen4-35B-A3B` |
| Qwen4 공식 GitHub | `https://github.com/QwenLM/Qwen4` |
| Docker 이미지 태그 목록 | `https://hub.docker.com/r/vllm/vllm-openai/tags?name=qwen4` |
| HF Transformers Qwen4 문서 | `https://huggingface.co/docs/transformers/main/en/model_doc/qwen4` |

## 2. vLLM 버전 확인 (registry 실측)

이미지 `vllm/vllm-openai:qwen4-arm64-cu132` — Docker Hub registry manifest/blob 직접 조회 결과:

| 항목 | 값 |
|---|---|
| Build commit | `f247de72ba79b767ef778ec3b8ae042f77f56c13` (GitHub 태그 미존재 = release 브랜치 빌드) |
| 빌드 / 푸시 | 2026-12-03T12:38Z / 2026-12-04T02:02Z |
| CUDA | 13.2.1 (`CUDA_VERSION=13.2.1`, cudart 13.2.75-1) |
| 요구 드라이버 | `cuda>=13.2 … driver>=580,driver<581` → 우리 **580.95.05 충족** ✅ |
| 아키텍처 | linux/arm64 (GB10 = ARM host) |
| 사이즈 | 압축 11.0 GB (`full_size=11006086525`) |
| digest | `sha256:d835af2c76ac370346ada7d8e8e61152fbf0a401b03f7732be3039fb49951d67` |

**중요**: `vllm/vllm-openai:latest`(2026-11-16)와 정식 `v0.34.0`(2026-11-16)에는 **Qwen4 지원이 없다** (v0.34.0 릴리스 노트의 신규 모델 목록에 Qwen4 없음 — 11-16 빌드는 출시 전). Qwen4는 day-0 전용 이미지 태그를 써야 한다.
- 참고 (v0.34 계열 breaking): 기본 `--block-size` 16→64, extensible KV cache 기본 ON(`--gpu-memory-utilization` 생략 권장), Model Runner V1 제거, `huggingface_hub>=2.0.0`.
- 참고 (vLLM Ascend 문서가 적시): Qwen4 데이는 **v0.34.0 기반**, 우리 이미지는 그 이후 최신판.

## 3. 다운로드

```bash
# HF 토큰 (미설정 시)
export HF_TOKEN="hf_xxx..."

# ① 체크포인트 56.1 GiB — safetensors 33 shards
hf download Qwen/Qwen4-35B-A3B-FP8
# 진행률/완료 확인 (다른 터미널):
du -sh ~/.cache/huggingface/hub/models--Qwen--Qwen4-35B-A3B-FP8          # → ~56G
ls ~/.cache/huggingface/hub/models--Qwen--Qwen4-35B-A3B-FP8/snapshots/*/  # → 33 shards + config.json

# ② (선택, 강력 권장) 한자 픽스 LoRA — peft/ 하위만 14.5 MB
hf download LPFchan/Qwen4-35B-A3B-Multilingual-Fix-LoRA --include "peft/*" \
  --local-dir ~/models/qwen4-multilingual-fix-lora
# 확인:
ls ~/models/qwen4-multilingual-fix-lora/peft/     # → adapter_config.json  adapter_model.safetensors

# ③ Docker 이미지 11 GB
docker pull vllm/vllm-openai:qwen4-arm64-cu132
docker images | grep qwen4-arm64
```

**디스크 요구**: 가중치 56.1 GB + 이미지(압축 해제 후) ~38 GB + 커널 캐시 ~2 GB. 12-06 실측 여유 572 GB ✅
**메모리 요구**: GPU 상주 39.7 GB + **호스트 RAM** n-gram PLE 20.5 GB (기본 호스트 offload). 8003이 상주 중이면 언로드 후 기동 (§7).

## 4. 런칭 스크립트

### 파일: `/home/joons/scripts/sync-vllm-spark-128gb-qwen4-35b.sh`

NVIDIA Sync 스크립트 형태(`docker run -d` + `docker wait` 포그라운드 블로킹, EXIT 트랩에서 stop/rm)를 유지하고, **serve 플래그는 vLLM 공식 레시피와 동일**하게 가져간다. (기존 4개 스크립트와 동일한 방식)

### 공식 레시피 vs 저장본 차이 (flash-next §3과 같은 형식)

| 항목 | 공식 레시피 | 저장본 | 사유 |
|---|---|---|---|
| `PORT` | 8000 | **8104** | 백엔드는 81xx (기존 8100/8101/8102/8103 다음) |
| `--host` | 생략(기본 127.0.0.1) | **`0.0.0.0`** | LAN 직접 접근(Cherry Studio/모바일) + 기존 통일 |
| `--moe-backend` | 생략(`auto`) | **`marlin`** | Known: `flashinfer_cutlass`가 공식 FP8 block-scaled 가중 미지원으로 기동 실패 (GB10 실측) |
| env | 없음 | **`VLLM_ENGINE_READY_TIMEOUT_S=1800`** | 공식 Spark 노트: 다운로드 후 첫 기동이 600s ready 타임아웃 초과 |
| `--gpu-memory-utilization` | 미설정 | **0.80 (12-06 튜닝)** | KV 캐시 여유 확보. 0.70 → 0.80으로 상향 (KV ~7.6 → ~20 GiB, 여유 ~16 GB) |
| 그 외 전체 | — | 동일 | trust-remote-code, prefix-caching, kv fp8, indexer fp8, max-model-len auto, batched 8192, disable-flashinfer-autotune, tool/reasoning parser qwen4, MTP 3 + index_share |

### 스크립트 내용 (실제 저장본과 동일)

```bash
#!/usr/bin/env bash
set -euo pipefail

# Recipe: Qwen4-35B-A3B-FP8 on DGX Spark 128GB — vLLM
# Model recipe (serve flags kept identical to it):
#   https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B  (official vLLM recipe, DGX Spark GB10)
# Script shape: NVIDIA Sync launch-script base (playbook-vllm assets)
# vLLM binds 0.0.0.0:8104 ; vllm-wake-proxy proxies :8004 → :8104
NAME="vllm-spark-128gb-qwen4-35b"
PORT=8104
HF_CACHE_DIR="${HF_HOME:-$HOME/.cache/huggingface}"
CONTAINER_ID=""
WAITER=""
STATUS_FILE="$(mktemp)"

cleanup() { /* EXIT 트랩: waiter kill, docker stop+rm, status file rm */ }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

mkdir -p "${HF_CACHE_DIR}"
docker rm -f "${NAME}" >/dev/null 2>&1 || true

# 2026-12-06 튜닝: KV 캐시 여유 확보를 위해 gpu-memory-utilization 0.80 설정
#   (0.70에서 상향: KV ~7.6 GiB → ~20 GiB, 여유 ~16 GB)
CONTAINER_ID="$(docker run -d \
  --name "${NAME}" \
  --gpus all --ipc host --network host --shm-size=16g \
  --ulimit memlock=-1 --ulimit stack=67108864 \
  -e "HF_TOKEN=${HF_TOKEN:-}" \
  -e "VLLM_ENGINE_READY_TIMEOUT_S=1800" \
  -v "${HF_CACHE_DIR}:/root/.cache/huggingface" \
  vllm/vllm-openai:qwen4-arm64-cu132 \
  --model Qwen/Qwen4-35B-A3B-FP8 \
  --host 0.0.0.0 \
  --port "${PORT}" \
  --gpu-memory-utilization 0.80 \
  --trust-remote-code \
  --enable-prefix-caching \
  --kv-cache-dtype fp8 \
  --attention-config.indexer_kv_dtype fp8 \
  --max-model-len auto \
  --max-num-batched-tokens 8192 \
  --disable-flashinfer-autotune \
  --moe-backend marlin \
  --enable-auto-tool-choice \
  --tool-call-parser qwen4 \
  --reasoning-parser qwen4 \
  --speculative-config '{"method":"mtp","num_speculative_tokens":3,"index_share_for_mtp_iteration":true}')"

docker wait "${CONTAINER_ID}" > "${STATUS_FILE}" &
WAITER=$!
wait "${WAITER}"
# ... exit 코드 판정 후 exit
```

권한: `chmod +x /home/joons/scripts/sync-vllm-spark-128gb-qwen4-35b.sh` (완료), `bash -n` 문법 검사 통과.

> **스크립트 동작 주의 (flash-next 문서 §3 실측과 동일)**: `docker run -d` 후 `docker wait`을
> 백그라운드로 띄우고 **exit 코드가 나올 때까지 포그라운드로 블로킹**한다. wake proxy는 이
> 스크립트를 `Popen(bash)` 백그라운드로만 실행해야 하며, NVIDIA Sync 앱처럼 종료를 기다리는
> 경로는 종료 시 `docker rm`으로 컨테이너를 지운다(wake proxy는 `docker start` 쓰므로 영향 없음).
> `--restart` 정책 미설정 = 재부팅 후 자동 기동 안 됨(클라이언트 접속 시 wake).

### (선택) LoRA 자동 활성 조건 — 미설계 상태

LoRA는 **스크립트에 미반영**(레시피 동일 유지 원칙). 필요해지면 아래를 스크립트에 추가한다:
```bash
LORA_DIR="${HOME}/models/qwen4-multilingual-fix-lora"
LORA_MOUNT=(); LORA_ARGS=()
if [ -f "${LORA_DIR}/peft/adapter_model.safetensors" ]; then
  LORA_MOUNT=(-v "${LORA_DIR}:/lora/multilingual-fix:ro")
  LORA_ARGS=(--enable-lora --max-loras 1 --max-lora-rank 32
             --lora-target-modules lm_head
             --lora-modules "multilingual-fix=/lora/multilingual-fix/peft")
fi
# docker run 인자에 "${LORA_MOUNT[@]}" / "${LORA_ARGS[@]}" 삽입
```
주의: lm_head LoRA 활성 시 `prompt_logprobs` 사용 불가(서버 전체). 한자 체감 후 켜는 것을 권장.

## 5. Hermes config 수정

### 파일: `/home/joons/.hermes/config.yaml`

agent가 보안상 수정 차단 → **사용자 수동 완료 (12-06)**. 라인번호는 저장 전 실측값.

### 5-1. `model.aliases` 추가 (기존 alias 116~132행 다음, **133행부터**)

```yaml
    "Qwen4-35B-A3B-FP8":
      model: Qwen/Qwen4-35B-A3B-FP8
      provider: custom
      base_url: "http://localhost:8004/v1"
```
역할: `/model <alias>` 입력 시 provider=custom + base_url 라우팅.

### 5-2. `providers:` 개별 등록 (`joons-flash` 블록 2554~2559행 다음, **2564행부터**)

```yaml
  joons-qwen4:
    name: Qwen4
    base_url: http://localhost:8004/v1
    model: Qwen/Qwen4-35B-A3B-FP8
    discover_models: false
    api_key: ${HERMES_PROVIDER_JOONS_QWEN4_3C19F5A2_API_KEY}
```

- **각 모델 = 개별 provider** (Desktop picker가 provider 단위 노출, 단일 custom + list 방식은 1개만 보임)
- `api_key`: vLLM은 auth 없음 → placeholder. 커스텀 provider 필수 필드(없으면 picker 미노출)
- `discover_models: false` — 기존 4개와 통일 (true로 하면 프로브 발생)
- 검증: YAML 파싱 성공, alias/provider 값 정상 (`/api/servers` 및 파일 grep 확인)

### 5-3. `.env` 키

### 파일: `/home/joons/.hermes/.env` — **547행 추가 (agent 완료)**

```
HERMES_PROVIDER_JOONS_QWEN4_3C19F5A2_API_KEY=***
```
기존 FLASH/FP8/GEMMA/JOONS 키는 무변경. `.env`는 시크릿 전용(AGENTS.md 관례).

### Picker 작동 원리 (flash-next §4와 동일)

```
Desktop picker → model.options RPC → build_model_options_payload()
  → providers: 각 entry를 개별 provider로 표시 → api_key 없으면 행 제외
```

## 6. Known issues 대응 (영상 + upstream 검증)

| # | 이슈 | 근거 | 대응 |
|---|---|---|---|
| 1 | **간체 한자 혼입** — 한국어/영어 답변에 간체 한자 삽입. thinking ON 시 5→11%로 증가. BF16/FP8/GGUF, vLLM/llama.cpp/MLX 전부 재현 = 모델 자체 버그(출력층 편향) | HF discussions/45, GitHub QwenLM/Qwen4#15, 로컬리 영상 | `LPFchan/...Multilingual-Fix-LoRA` v2.0 (lm_head rank-29 PEFT). 한국어 실측 31/45(155자)→0/45, PPL +0.17%. §4-2 방식으로 활성. 요청 system 프롬프트에 언어 지정이 필요(LoRA card 검증 조건). 대안 기각: Ko-Gate/logit bias(측면 손상), CJK mask(원하는 한자까지 차단) |
| 2 | **생각 루프** — 코딩/디버그에서 답 없이 thinking만 반복 | 로컬리 영상 | 공식 샘플링: thinking ON `T=1.0, top_p=0.95, top_k=20` / OFF `T=0.7, top_p=0.8, top_k=20, presence_penalty=1.5` (요청측 설정) |
| 3 | **presence_penalty 상향 금지** — 한자 혼입률 상승 | 로컬리 영상 | 1.5 초과 금지 |
| 4 | **저비트 양자화 품질** — 2~3bit는 미최적화로 품질 급락. GGUF는 최신 GGML5 / UD-IQ4_XS 이상 | 로컬리 영상 | 공식 FP8 사용으로 해당 없음. 저비트 전환 시에만 적용 |
| 5 | **환각** — 원본 BF16도 일반 사실 질문에서 환각 잦음 | 로컬리 영상, GH#15 | 범용 만능 대신 **코딩 에이전트 워커용**으로 운용 |
| 6 | **무겁열 주의** — heretic v2/taste-only 등 후행 LoRA는 thinking 루프 증가·답변 미완성 보고. 아예 검열 제거 전용 모델이 낫다 | 로컬리 영상 | 미채택 |
| 7 | **NVFP4 KV 불가(GB10)** | recipes.vllm.ai Spark 노트, GH forum | `--kv-cache-dtype fp8` + `indexer_kv_dtype fp8` |
| 8 | **`flashinfer_cutlass` MoE 기동 실패** | LowKey88 GB10 실측 | `--moe-backend marlin` |
| 9 | **첫 기동 600s 초과** — 다운로드 후 첫 기동은 FlashInfer JIT/CUDA graph로 5~10분 | vLLM 공식 Spark known-issues | `VLLM_ENGINE_READY_TIMEOUT_S=1800`. wake proxy의 `wake_timeout_sec: 600`은 유지(재시도 시 캐시로 해결) |
| 10 | **prompt_logprobs** | LowKey88/LoRA card | lm_head LoRA OFF일 때만 사용 가능 |
| 11 | **DFlash2 drafter 미사용** — `RadixArk/Qwen4-35B-A3B-Dflash2`는 vLLM에서 `Qwen4Exp speculative decoding supports only its native MTP checkpoint` 실패 | LowKey88 Notes | MTP만 사용 (드래프트 모델 다운로드 불요) |

## 7. vLLM Wake Proxy config 수정

### 파일: `/home/joons/Project/02_vllm-wake-proxy/config.yaml` — `servers:` 마지막에 추가 (agent 완료)

```yaml
  - port: 8004
    backend_port: 8104
    label: qwen4-35b-a3b-fp8
    container: vllm-spark-128gb-qwen4-35b
    launch: ~/scripts/sync-vllm-spark-128gb-qwen4-35b.sh
```

역할: 8004 오픈, 첫 클라이언트 bytes(POST) 시 컨테이너 자동 로딩. **wake 트리거는 이 컴포넌트 전용**.

> **Fix 7·8·9 자동 적용 확인** (12-06): 이 4개 키 추가만으로 코드 수정 없이 전부 적용 —
> - GET/HEAD probe는 wake 없이 즉시 503 (`probe DROPPED`) — Desktop/gateway `/v1/models` 프로브 차단의 근원
> - 동일 컨테이너 Exit(1) 3회 연속 → 600초 wake 거부 (`state/backoff_vllm-spark-128gb-qwen4-35b.json`), monitor `/api/start`가 마커 삭제(수동 우선)
> - 모든 wake는 `wake.log`에 `WAKE request from <IP>: <method path>` 기록
> 상세: `/home/joons/Project/01_setup/2026-12-05_model_wake_fixes.md` §5~§7

## 8. vLLM Monitor config 수정

### 파일: `/home/joons/Project/03_vllm-monitor/config.yaml` — `servers:` 마지막에 추가 (agent 완료)

```yaml
  - port: 8004
    backend_port: 8104
    label: qwen4-35b-a3b-fp8
    model: Qwen/Qwen4-35B-A3B-FP8
    container: vllm-spark-128gb-qwen4-35b
    launch: ~/scripts/sync-vllm-spark-128gb-qwen4-35b.sh
```

역할: 웹 대시보드(5002)에 8004 표시 + 수동 Load/Unload.

> **R&R**: monitor는 **`backend_port`(127.0.0.1:8104)만 probe** (프론트 포트 probe는 wake proxy를 깨우는 함정).
> 자동 로딩 없음(`auto_load: False`). 로딩 트리거는 wake proxy 전용.
> **config는 프로세스 기동 시 1회만 로드** (`app.py:128 CFG = load_config()`, 리로드 루프 없음)
> → **재시작 필수**. 미재시작 시 대시보드 미표시 + `/api/start` 404 (`port not configured`).

## 9. 서비스 재시작

```bash
# ① wake proxy — 확인: LISTEN
sudo systemctl restart vllm-wake-proxy.service
ss -tln | grep :8004                                  # → 0.0.0.0:8004 LISTEN

# ② monitor — 확인: 8004 노출
sudo systemctl restart vllm-monitor.service
systemctl is-active vllm-monitor.service              # → active
curl -s localhost:5002/api/servers | python3 -m json.tool | grep -A3 8004

# ③ 게이트웨이 (마지막 — 현재 Desktop 세션 종료됨, 사용자 인지)
sudo systemctl restart hermes-serve.service
systemctl is-active hermes-serve.service              # → active
```

**실측 상태 (12-06 14:0x)**: ①② 완료 — `8004 LISTEN` 확인, `/api/servers`에 `8004 qwen4-35b-a3b-fp8 Qwen/Qwen4-35B-A3B-FP8` 노출 확인. ③ 미수행(세션 유지 위해 사용자 판단).

## 10. GPU 메모리 공존 예산 (flash-next 문서 §9 함정)

동시 상주 모델의 `--gpu-memory-utilization` 합이 **~0.8을 넘으면** 두 번째 모델이
`Free memory ... less than desired`로 **Exit(1)**. 현재 실측 예산:

| 포트 | 모델 | gpu-util | 상태 |
|---|---|---|---|
| 8000→8100 | nvidia/Qwen3.8-27B-NVFP4 | 0.47 | **상시** |
| 8001→8102 | Qwen/Qwen3.8-27B-FP8 (27B) | 0.54 | on-demand |
| 8002→8101 | google/gemma-4-E4B-it | 0.20 | on-demand |
| 8003→8103 | nvidia/Qwen3.8-Flash-Next-FP4-Local | 0.80 | on-demand, **상주 시 나머지 단독만** |
| 8004→8104 | **Qwen/Qwen4-35B-A3B-FP8** | **0.80 (12-06 튜닝)** | on-demand |

- 8003 Flash-Next와 8004 Qwen4는 **상호 배타**로 운용 (둘 다 대형. 12-06 실측: 8003 상주 중 GPU 94.5 GB).
- 기동 전 확인: `nvidia-smi --query-compute-apps=pid,used_memory --format=csv` → 8004 전용 여유 확인 후 기동. 필요 시 대시보드에서 unload.
- 튜닝 순서 (레시피 동일 유지 후 추후): 첫 기동에서 KV 토큰 수/성능 확인 → 부족하면 `--gpu-memory-utilization` 명시(단독 0.62~0.68, 공존 시 낮게) + `--max-model-len` 고정(262144 등).

## 11. 포트 매핑 정리

- 8000 → 8100 — nvidia/Qwen3.8-27B-NVFP4 (상시)
- 8001 → 8102 — Qwen/Qwen3.8-27B-FP8 (on-demand)
- 8002 → 8101 — google/gemma-4-E4B-it (on-demand, coexist)
- 8003 → 8103 — nvidia/Qwen3.8-Flash-Next-FP4-Local (on-demand)
- **8004 → 8104 — Qwen/Qwen4-35B-A3B-FP8 (on-demand, 신규)**

## 12. 새 모델 등록 체크리스트 결과 (5곳 — flash-next §9 일반화)

| # | 대상 | 파일 경로 | 상태 |
|---|---|---|---|
| 1 | launch 스크립트 | `/home/joons/scripts/sync-vllm-spark-128gb-qwen4-35b.sh` | ✅ (신규, `bash -n` 통과, chmod +x) |
| 2 | wake proxy servers | `/home/joons/Project/02_vllm-wake-proxy/config.yaml` | ✅ (8004→8104) |
| 3 | monitor servers (+`model:`) | `/home/joons/Project/03_vllm-monitor/config.yaml` | ✅ |
| 4 | Hermes aliases + provider (+`.env` 키) | `/home/joons/.hermes/config.yaml`, `/home/joons/.hermes/.env` | ✅ (config 사용자 수동 133·2564행 / .env agent 547행) |
| 5 | 서비스 재시작 | vllm-wake-proxy / vllm-monitor / hermes-serve | ✅ ①② / ⬜ ③ (hermes-serve — 세션 종료) |

## 13. 기동·검증 (다운로드 완료 후)

```bash
# flash-next 때 통과한 검증 순서 그대로:
bash ~/scripts/sync-vllm-spark-128gb-qwen4-35b.sh &        # 기동 (첫 회 ~5-10분)
curl -s localhost:8004/v1/models                            # Up 시 200, model id: Qwen/Qwen4-35B-A3B-FP8
curl -s -o /dev/null -w '%{http_code}\n' -m 3 localhost:8002/v1/models  # 503 (probe never-wake 유지)
journalctl --since "-2 min" | grep "Started docker-"        # launch 1건만
docker logs vllm-spark-128gb-qwen4-35b 2>&1 | grep -iE "KV cache|error|GPU KV"   # KV 토큰 수 기록

# 한자/생각루프 스모크 (공식 non-thinking 샘플링):
curl -s localhost:8004/v1/chat/completions -H 'Content-Type: application/json' -d '{
  "model": "Qwen/Qwen4-35B-A3B-FP8",
  "messages": [
    {"role": "system", "content": "당신은 한국어로만 답변하는 어시스턴트입니다."},
    {"role": "user", "content": "MoE 모델을 한 문단으로 설명해줘."}
  ],
  "reasoning_effort": "none",
  "temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5
}'
# thinking 버전: "reasoning_effort": "low", "temperature": 1.0, "top_p": 0.95, "top_k": 20 (presence_penalty 제외)
# 한자 검사: 응답에 [\u4e00-\u9fff] 가 없어야 함. thinking ON에서 자주 재현되니 ON/OFF 둘 다.
```

## 14. 진행 기록

| 일자 | 내용 |
|---|---|
| 2026-12-06 | 소스 다중 비교(NVIDIA 공식 부재 확인), vLLM 버전 registry 실측, 스크립트 작성(초안 → **공식 레시피 동일본으로 교체**), wake proxy/monitor config 추가, `.env` 키 추가(547행) |
| 2026-12-06 | flash-next 문서 §9 대조로 누락 3건 발견·조치: ① Hermes aliases/providers 미등록 → 사용자 수동 완료(133·2564행, YAML 파싱 검증) ② GPU_UTIL 임의 값(0.62) → 레시피 동일(생략)으로 교정 ③ monitor 재시작 "자동 반영" 오판 정정(`app.py:128` 단일 로드 실측) → §8에 명시 |
| 2026-12-06 | wake proxy / monitor 재시작 완료 → `8004 LISTEN`, `/api/servers` 8004 노출 확인 |
| 2026-12-06 | **monitor UI 개선**: ① 시스템 카드(CPU/GPU/RAM/Storage) 세로 크기 ~10% 감소, 폰트 축소 ② Trend 차트 높이 감소 ③ 모델 카드 정렬 변경 — 로딩된 모델(busy/idle)을 먼저 표시, 같은 그룹 내 포트 번호 순 |
| 2026-12-06 | **메모리 튜닝**: KV 캐시 여유 확보를 위해 `--gpu-memory-utilization 0.80` 설정. 0.70 → 0.80으로 상향 (KV ~7.6 GiB → ~20 GiB, 여유 ~16 GB). 스크립트 수정 완료, 재시작 필요. §10, §4 표 업데이트 |
| **대기** | 사용자 다운로드(§3 ①②③) → 기동·검증(§13) → hermes-serve 재시작(§9 ③) → KV/한자 결과 반영해 튜닝(§10) |

## 15. 참고

- `/home/joons/Project/Qwen3.8_flash_next_setup.md` — 이 문서의 원본 형식, §9 체크리스트
- `/home/joons/Project/01_setup/2026-12-05_model_wake_fixes.md` — Fix 7·8·9 (probe never-wake, dead-model 백오프, wake 로그)
- `/home/joons/Project/01_setup/initial_setup.md` — 최초 인프라
- `/home/joons/Project/02_vllm-wake-proxy` = wake proxy (자동 로딩 트리거 전용)
- `/home/joons/Project/03_vllm-monitor` = 웹 대시보드 5002 (수동 Load/Unload)
- 두 폴더 config는 **서로 다른 R&R** — 둘 다 추가 필요
- `/home/joons/Project/backup/02_vLLM_monitering_back` — 백업 본, 수정 불가
- NVIDIA Sync 앱 사용 안 함 — 수동 스크립트 기반 (스크립트는 NVIDIA Sync 등록과 동일 형태 유지)
- **PITFALL (기억)**: NVIDIA Sync 스크립트는 종료 시 `docker rm` — 컨테이너 `missing`은 크래시가 아니라 정상 stopped. 재기동은 `~/scripts/sync-vllm-spark-128gb-*.sh`
