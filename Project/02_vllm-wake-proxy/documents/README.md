# vllm-wake-proxy

AI TOP Atom (DGX Spark, GB10)에서 vLLM 컨테이너를 **채팅 시작 시점에 자동 로딩**하는
투명 TCP wake-proxy 서비스.

| 항목 | 내용 |
|---|---|
| 문서 버전 | 1.2 |
| 작성일 | 2026-12-04 |
| 마지막 수정 | 2026-12-05 |
| 대상 | `/home/joons/Project/02_vllm-wake-proxy/` |
| 분리 출처 | `02_vLLM_monitering` (단일 프로세스) → wake proxy만 분리 |

## R&R

| 항목 | 내용 |
|------|------|
| **역할** | 공개 포트(8000/8001/8002) 점유 → 첫 바이트 감지 → `ensure_container()` → vLLM 백엔드로 포워딩 |
| **부역할 없음** | 상태 조회, UI, suppress 로직 없음 — 모델 깨우는 것만 |
| **wake 동작** | 컨테이너 존재 → `docker start` / 컨테이너 없음 → launch 스크립트(`~/scripts/sync-*.sh`) 실행 |
| **suppress 없음** | 꺼진 모델은 다음 요청 시 항상 wake (사용자 편의: Unload 후 재채팅 시 자동 로딩) |
| **SSE** | raw TCP pipe — 스트리밍 무손실 |
| **passive 폴백** | 공개 포트를 vLLM 컨테이너가 직접 점유 중이면 바인딩 실패 → passive (wake 기능 비활성, 30초 재시도) |

## 포트 매핑

| 공개 포트 (wake proxy) | 백엔드 포트 (vLLM bind, 0.0.0.0) | 모델 | 컨테이너 |
|------------------------|----------------------------------|------|----------|
| 8000 | 8100 | `nvidia/Qwen3.8-27B-NVFP4` | `vllm-spark-128gb-qwen38-27b` |
| 8001 | 8102 | `Qwen/Qwen3.8-27B-FP8` | `vllm-spark-128gb-qwen38-fp8` |
| 8002 | 8101 | `google/gemma-4-E4B-it` | `vllm-spark-128gb-gemma4-e4b` |

- **공개 포트** = 클라이언트(Hermes Desktop, Cherry Studio, 모바일)가 접속하는 포트
- **백엔드 포트** = vLLM이 직접 바인딩하는 포트 (`--host 0.0.0.0`, LAN 직접 접근 가능)
- **주의**: FP8=8102, gemma4=8101 (8101이 gemma4 전용 예약 포트)

### 레거시 컨테이너 주의

NVFP4 컨테이너가 `--port 8000`으로 실행 중이면 (이전 수동 로딩 시 생성),
wake proxy가 8000 바인딩에 실패하여 **passive** 상태가 된다.
이 경우 wake proxy의 자동 로딩 기능이 8000에서 동작하지 않으며,
모델 언로드 후 재로딩 시 스크립트값(`PORT=8100`)이 적용되어 정상 동작한다.

## 파일 구조

```
02_vllm-wake-proxy/
├── wake_proxy.py        # WakeProxy + ensure_container + sample_docker
├── config.yaml          # 서버 3개 + wake_timeout_sec
├── .venv/               # Python venv (requests, pyyaml)
├── wake.log             # rotating log (1MB × 3)
└── documents/
    └── README.md        # 본 문서
```

## systemd

```ini
# /etc/systemd/system/vllm-wake-proxy.service
[Service]
Type=simple
User=joons
WorkingDirectory=/home/joons/Project/02_vllm-wake-proxy
ExecStart=/home/joons/Project/02_vllm-wake-proxy/.venv/bin/python \
          /home/joons/Project/02_vllm-wake-proxy/wake_proxy.py
Restart=always
RestartSec=3
```

## 의존성

- Python: `requests`, `pyyaml`
- 시스템: `docker` CLI (joons 사용자는 docker group 소속)
- launch 스크립트: `/home/joons/scripts/sync-vllm-spark-128gb-*.sh`
  - `--host 0.0.0.0` (LAN 직접 접근 가능)
  - `--port` = 백엔드 포트 (8100/8102/8101)
  - NVIDIA Sync 의존성 없음 (2026-12-04 제거)

## 관련 서비스

| 서비스 | 포트 | 역할 |
|--------|------|------|
| `vllm-wake-proxy.service` | 8000/8001/8002 | 자동 로딩 (본 서비스) |
| `vllm-monitor.service` | 5002 | 대시보드 + 수동 Load/Unload + 외부 쿨링팬 API |

## FR 매핑 (03_vllm-monitor/documents/requirements.md)

- **FR-4.0** wake 프록시 (옵션 B) → 본 서비스 전체
- **FR-4.1** (보조) 프로필 config 감시 → **폐기** (wake proxy가 대체, `auto_load: false`)

## ensure_container() 로직

```
docker inspect <container>
├── Running      → (0, "already running")
├── Exists       → docker start <container>
└── Missing
    ├── launch 스크립트 없음  → (1, error)
    ├── 스크립트 이미 실행 중 → (1, "launch script already running")
    └── 스크립트 실행         → Popen(bash script, start_new_session=True)
                                → (0, "launch script started")
```

- `pgrep -f <script>` 가드로 이중 실행 방지
- 컨테이너 삭제 후 재생성 (launch 스크립트가 `docker rm -f` 후 `docker run -d`)

## 로그

`wake.log` (rotating, 1MB × 3)

주요 로그:
```
wake proxy: :8000 → 127.0.0.1:8100 (wakes container on first bytes)
proxy 8000: wake from 127.0.0.1 OK (82.3s) → forwarding
proxy 8000: bind failed ([Errno 98] Address already in use) — passive, retrying in 30s
proxy 8000: probe DROPPED from 192.168.219.115 — read-only probe while stopped, no wake: POST /api/show HTTP/1.1
```

## wake 금지 규칙 (fix 9, 2026-12-06)

stopped 상태에서 wake를 일으키지 않는 요청 (503 즉시 반환):

1. **모든 GET/HEAD** (`_is_probe`) — 모델 미선택 시 Hermes/Desktop가 보내는
   `/version`, `/api/tags`, `/v1/props`, `/v1/models` 탐색 (fix 8)
2. **Ollama 네이티브 메타데이터 POST** (`_is_ollama_native_probe`) —
   `POST /api/show`, `/api/tags`, `/api/version`, 그리고 `prompt` 필드가 없는
   `/api/generate`·`/api/chat`

fix 9 근거: Hermes Desktop의 모델 카탈로그 리졸버
(`hermes_cli/models_local.py::ollama_model_supports_thinking`,
`agent/model_metadata.py::_ollama_show`)가 config의 모든 local provider를
`POST /api/show {"name": ...}`로 점검한다 (판별 캐시 TTL 300초). 이 POST는
추론 트래픽이 아닌데 GET-only 규칙을 통과해서, stopped provider의 wake를
반복 발동시켰다 (monitor launch → OOM → 10분 루프). vLLM은 Ollama 네이티브
경로를 응답할 수 없으므로 wake 대상에서 제외하는 것이 옳다.
`prompt` 필드가 실제 존재하는 `/api/generate`·`/api/chat`은 진짜 추론이므로
wake 유지. OpenAI-compat (`/v1/*`) POST는 전부 wake 유지.

## Hermes Desktop config.yaml (providers)

Hermes Desktop에서 모델 선택 시 wake proxy를 통해 vLLM을 자동 로딩하려면
`~/.hermes/config.yaml`에 각 모델을 개별 provider로 등록해야 한다.
(2026-12-05 추가 — Desktop model picker가 provider 목록 기반으로 모델 표시)

```yaml
providers:
  joons:          # NVFP4 (on-demand, 8000 → wake proxy)
    name: NVFP4
    base_url: http://192.168.219.115:8000/v1
    model: nvidia/Qwen3.8-27B-NVFP4
    discover_models: false
    api_key: ${HERMES_PROVIDER_JOONS_..._API_KEY}   # placeholder "not-needed"
  joons-fp8:      # FP8 (on-demand, 8001 → wake proxy)
    name: FP8
    base_url: http://localhost:8001/v1
    model: Qwen/Qwen3.8-27B-FP8
    discover_models: false
    api_key: ${HERMES_PROVIDER_JOONS_FP8_..._API_KEY}
  joons-gemma:    # Gemma4 (on-demand, 8002 → wake proxy)
    name: Gemma4
    base_url: http://localhost:8002/v1
    model: google/gemma-4-E4B-it
    discover_models: false
    api_key: ${HERMES_PROVIDER_JOONS_GEMMA_..._API_KEY}
  joons-flash:    # Flash (on-demand, 8003 → wake proxy)
    name: Flash
    base_url: http://localhost:8003/v1
    model: nvidia/Qwen3.8-Flash-Next-FP4-Local
    discover_models: false
    api_key: ${HERMES_PROVIDER_JOONS_FLASH_..._API_KEY}
```

- **모두 on-demand**: wake proxy가 첫 요청 시에만 해당 컨테이너 로딩
- `discover_models: false` — serve가 `/v1/models` 프로브 없이 `model:` 필드에서 모델명 사용.
  **true로 하면 안 됨**: serve가 model picker 구성 시 4개 provider 모두를 동시에 프로브 →
  wake proxy가 4개 컨테이너 동시 로딩 → 128GB 통합 메모리에서 메모리 압력 →
  실행 중 vLLM 추론 스톨 → watchdog "no token growth for 30s+" 에러 (2026-12-05 실사례)
- **NVFP4**는 외부 IP(192.168.219.115) 사용 — 나머지 3개는 localhost (serve가 DGX에서 돌므로)
- `api_key`는 vLLM이 auth 없으므로 placeholder(`not-needed`) — Hermes custom provider 필수 필드
- 실제 값은 `~/.hermes/.env`에 저장
- config 변경 후 `sudo systemctl restart hermes-serve.service` 필요

## 변경 이력

| 날짜 | 변경 |
|------|------|
| 2026-12-04 | `02_vLLM_monitering`에서 분리. `--host 0.0.0.0` 변경. NVIDIA Sync 의존성 제거. |
| 2026-12-05 | Hermes Desktop `config.yaml` providers 4개(NVFP4/FP8/Gemma4/Flash) 등록. Desktop model picker가 provider 목록 기반으로 모델 표시하므로 개별 provider 등록 필수. `discover_models: false`로 통일 — true일 때 serve의 동시 프로브가 4개 컨테이너 동시 로딩을 유발 (메모리 압력 → watchdog 에러). NVFP4도 on-demand (always-on 제거). |
| 2026-12-06 (fix 9) | Ollama 네이티브 메타데이터 POST wake 차단. Desktop 카탈로그 리졸버가 stopped provider를 `POST /api/show`로 점검(300초 TTL 재시도) → GET-only 규칙 우회로 wake 반복 발동(27B OOM 루프). `_is_ollama_native_probe()` 신설로 `/api/show`·`/api/tags`·`/api/version` 및 `prompt` 없는 `/api/generate`·`/api/chat`을 probe 취급(503, no wake). OpenAI-compat POST와 `prompt` 포함 Ollama 생성 요청은 wake 유지. 테스트 6개 추가(29 passed). |
