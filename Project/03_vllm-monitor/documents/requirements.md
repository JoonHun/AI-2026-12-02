# requirements.md

| 항목 | 내용 |
|---|---|
| 문서 버전 | 2.0 |
| 작성일 | 2026-12-02 |
| 업데이트 | 2026-12-04 (wake proxy 분리, 서버 3개, NVIDIA Sync 제거, 폴링 5s/10s, UI 개선) |
| 대상 | `/home/joons/Project/03_vllm-monitor/` |
| reference | `llama-monitor` (JoonHun/AI_Environment → `services/llama-monitor`) |
| 검증 환경 | AI TOP Atom (DGX Spark, GB10), vLLM 0.31.0, 2026-12-02 실측 |

---

## 1. 프로젝트 개요

### 1.1 목적

AI TOP Atom에서 Docker로 동작하는 **vLLM 컨테이너**의 추론 상태를
LAN 브라우저(`192.168.219.115:5002`)에서 즉시 확인하는 대시보드 +
컨테이너 생명주기 관리(unload/start) 도구 + 외부 쿨링팬(ESP32) 연동.

> "요청이 **추론 중인가**, **대기 중인가**, **멈췄나**, **아예 꺼져 있나**?"
> 를 한 화면에서 판단. llama-monitor(5002, llama.cpp)의 검증된 패턴을
> vLLM 환경에 이식.

**2026-12-04 변경:** 모델 자동 로딩(wake)은 본 서비스에서 분리되어
`vllm-wake-proxy.service`(02_vllm-wake-proxy)가 담당한다.
본 서비스는 **상태 조회 + 수동 Load/Unload + 팬 API**만 한다.

### 1.2 대상 서버

| 포트 (공개) | 백엔드 포트 | 모델 | 컨테이너 | 용도 |
|------|------|----------|------|------|
| 8000 | 8100 | `nvidia/Qwen3.8-27B-NVFP4` | `vllm-spark-128gb-qwen38-27b` | 메인(한국어/코딩), Hermes 기본 |
| 8001 | 8102 | `Qwen/Qwen3.8-27B-FP8` | `vllm-spark-128gb-qwen38-fp8` | 대안(고성능), Cherry Studio |
| 8002 | 8101 | `google/gemma-4-E4B-it` | `vllm-spark-128gb-gemma4-e4b` | 간단 영어 대화 |

세 모델은 GB10 통합 128GB에서 **최대 2개 병행** (8000+8002 또는 8001+8002).
8000(NVFP4)과 8001(FP8)은 **동시 로딩 금지** — 메모리 충돌.

**2026-12-04:** vLLM `--host 0.0.0.0`으로 변경 — LAN에서 백엔드 포트(8100/8102/8101)
직접 접근 가능 (Cherry Studio, 모바일용). wake proxy 경유(8000/8001/8002)도 동시 가능.

### 1.3 비 목적 (Out-of-Scope)

- **모델 자동 로딩 (wake)** → `vllm-wake-proxy.service` (02_vllm-wake-proxy)가 담당
- 추론 요청 생성 (speed-test 제외 — 진단용 1회성)
- 인증/접근제어 (LAN 신뢰망 가정. 쓰기 엔드포인트에 선택적 secret 옵션)
- 모델 변경/다운로드 (HF CLI 영역)
- **idle 자동 unload** — 2026-12-02 결정: 수동 unload만 사용 (사용 빈도 낮음)
- **NVIDIA Sync 앱 의존성** — 2026-12-04 제거 (스크립트 독립 실행)

---

## 2. reference 모델 — llama-monitor

기존 llama.cpp 모니터의 검증된 설계 자산 (이 프로젝트의 뼈대).

### 2.1 계승하는 설계 원칙 (전부 유지)

| # | 원칙 | 설명 |
|---|------|------|
| 1 | **캐시 서빙** | 백그라운드 스레드가 N초 주기로 샘플링 → API는 캐시만 서빙. 느린 subprocess(nvidia-smi 등)가 API 응답을 절대 막지 않음 |
| 2 | **stale 플래그** | 샘플이 최신이 아니면 "마지막 알려진 값 + 오래됨 표시". 침묵 대신 표시 |
| 3 | **상태머신 가시화** | 현재 단계를 스테퍼로 강조 — "추론 중인가 멈췄나"의 1차 판단 근거 |
| 4 | **수집기 예외 삼키기** | 한 수집기 죽음이 서비스 전체를 죽이지 않음 (try/except + 로깅) |
| 5 | **레이아웃 v3** | 헤더·시스템 4카드·Trend **고정**, `#servers` 영역만 내부 세로 스크롤 (페이지 스크롤 0) |

### 2.2 계승하는 기술 스택

- Flask + waitress (싱글 프로세스, `waitress.serve`, thread=True)
- 링버퍼(`collections.deque`) 추세 저장, Chart.js 렌더
- Tailwind CDN + Inter + 다크 테마 (`#0f172a` body / `#1e293b` card)
- 용량: **십진 GB (1000³), 소수 2자리** (`round(x,2)` + `toFixed(2)`)
  - RAM: `/proc/meminfo`의 "kB"는 실체 KiB → `kB*1024/1000³`
  - Storage: `shutil.disk_usage()` true bytes → `÷1000³`, `/` 마운트 우선
- 로깅: rotating file (`logs/monitor.log`, 2MB×3)
- config: `config.yaml` + 기본값 deep-merge

### 2.3 폐기하는 부분 (llama.cpp 전용)

| 폐기 | 이유 |
|------|------|
| journal 로그 파싱 (정규식 9종, `n_gen`/`tg`/`draft acceptance` 등) | vLLM은 `/metrics` (Prometheus)가 1급 데이터 소스 — **client-agnostic 수집은 metrics로 달성** |
| `/slots` API probe | vLLM에 없음 → `/metrics`의 `num_requests_running/waiting`으로 대체 |
| `backend_port` 프록시 개념 | 프록시 없는 구조 |
| `mode: on-demand/resident`, `journal_unit` | 컨테이너 상주 구조 |
| `systemctl --user stop` unload | `docker stop`으로 대체 |
| Keep 플래그 파일 | idle-unload가 없으니 무의미 |

---

## 3. 요구사항

### 3.1 FR — 서버 상태 감지 (핵심)

- **FR-1.1** 컨테이너 생명주기 상태 분류:
  | 상태 | 판정 |
  |------|------|
  | `busy` | `/health` 2xx + `num_requests_running > 0` |
  | `idle` | `/health` 2xx + running==0 |
  | `loading` | docker 컨테이너 `Running` + `/health` 실패 (모델 로딩 중, HTTP 아직 오픈 안 됨) |
  | `stopped` | docker 컨테이너 `Exited` (정상 종료 — 수동 unload 후) |
  | `down` | 컨테이너가 죽었으나 종료 코드가 0이 아님 (크래시) |
- **FR-1.2** docker 상태는 `docker inspect <container>` (ExitCode, State)로 판정 — 매 폴링 주기마다.
- **FR-1.3** down/stopped 상태일 때 UI 상단 **빨간 배너 + 사유**.
- **FR-1.4** 모델명/버전은 `/v1/models` + metrics `model_name` 라벨에서.

### 3.2 FR — 실시간 추론 지표 (metrics 기반, client-agnostic)

`GET /metrics` (vLLM 0.31, **`vllm:` 콜론 접두** — 실측 검증, metrics-format.md 참조):

| 지표 | 계산 | 소스 메트릭 |
|------|------|-------------|
| running / waiting | 게이지 직접 | `vllm:num_requests_running`, `vllm:num_requests_waiting` |
| **실시간 decode t/s** | 폴링 간 delta: `Δ(generation_tokens_total)/Δt` (5초 윈도우) | `vllm:generation_tokens_total` |
| **실시간 prefill t/s** | `Δ(prompt_tokens_total)/Δt` | `vllm:prompt_tokens_total` |
| KV 캐시 사용률 % | 게이지 직접 | `vllm:kv_cache_usage_perc` |
| 스펙뎁 채택률 | `Δ(accepted_tokens)/Δ(draft_tokens)` (세션 누적 + 최근 윈도우) | `vllm:spec_decode_num_accepted_tokens_total` / `vllm:spec_decode_num_draft_tokens_total` |
| TTFT / ITL | 히스토그램 `_sum/_count` 최근 윈도우 평균 | `vllm:time_to_first_token_seconds_*`, `vllm:inter_token_latency_seconds_*` |
| prefix 캐시 히트율 | `Δ(hits)/Δ(queries)` | `vllm:prefix_cache_hits_total` / `vllm:prefix_cache_queries_total` |

- **FR-2.1** delta 계산은 폴링 간 (기본 5초) 이전 샘플과 비교. 컨테이너 재기동/재시작(카운터 리셋) 감지 → 리셋 시 delta 0 처리.
- **FR-2.2** **hang 근사**: `running > 0` 지속 중인데 `generation_tokens`가 N초(기본 30초) 이상 증가 0 → 카드에 "⚠ 응답 없음 — 멈췄을 수 있음".

### 3.3 FR — 시스템 메트릭 (llama-monitor 원본 계승)

- GPU: `nvidia-smi` (util%, temp, power, 프로세스별 메모리)
- CPU: `/proc/stat` 2샘플 delta util%, `acpitz` thermal_zone0 온도
- RAM: `/proc/meminfo` (KiB→GB 환산)
- Storage: `shutil.disk_usage('/')`
- 샘플링 간격: 2초 (llama-monitor와 동일), 추세 링버퍼 1800점 (1시간 @2초)

### 3.4 FR — 생명주기 제어 (사용자 지시: 수동만)

- **FR-3.1 `POST /api/unload`** — `docker stop <container>` 즉시 실행.
  - 응답: `{"action":"stopped","port":8000,"status":"ok","container":"..."}`
  - 버튼 색 규칙 계승: 실행 중(loaded) → 빨강, stopped/down → 회색 비활성
- **FR-3.2 `POST /api/start`** — `docker start <container>` (신규, vLLM 추가).
  - 응답: `{"action":"started","port":8000,"status":"ok"}`
  - 카드에 stopped 상태일 때만 **Start** 버튼 표시
- **FR-3.3** `POST /api/speed-test` — `/v1/chat/completions` 단일 요청
  (prompts: "Count from 1 to 20..." 계열, max_tokens 제한).
  vLLM은 tps 미반환 → **wall-clock 계산** (요청 소요시간/생성 토큰).
  응답: `{prompt_tps, decode_tps, total_ms, tokens, ...}`
- **FR-3.4** **idle 자동 unload 없음** (2026-12-02 결정). 수동만.
- **FR-3.5** docker 명령 실행 시 30초 timeout, 실패 시 에러 메시지 반환 (500).

### 3.5 FR — chat 시작 시 모델 자동 로딩 → **분리된 서비스**

**2026-12-04:** wake proxy는 본 서비스에서 분리되어
`vllm-wake-proxy.service`(`02_vllm-wake-proxy`)가 담당한다.

- **FR-4.0** wake 프록시 → `02_vllm-wake-proxy/documents/README.md` 참조
  - 공개 포트(8000/8001/8002) 점유, vLLM 백엔드(8100/8102/8101)로 포워딩
  - `ensure_container()`: 컨테이너 존재 → `docker start` / 없음 → launch 스크립트
  - suppress 없음 — 꺼진 모델은 다음 요청 시 항상 wake
  - passive 폴백: 공개 포트를 vLLM이 직접 점유 중이면 바인딩 실패 → wake 비활성
- **FR-4.1** (보조) 프로필 config 감시 → **폐기** (wake proxy가 대체, `auto_load: false`)
- **FR-4.2** `GET /api/profiles` — 본 서비스 유지. 프로필 목록 + 매핑 서버 상태
  (wake 이력(`AUTOLOG`)은 wake proxy 로그로 이동)
- **FR-4.3** UI: **Profiles 패널** — 본 서비스 유지. 프로필별 모델·서버 상태 점 표시

### 3.6 FR — 외부 쿨링팬 API (원본 계약 유지 — ESP32)

- **FR-5.1** `GET /api/external-fan/temp` — `{"gpu_temp_c": <float>, "cpu_temp_c": <float>}`
  - 샘플 stale(>30초) 시 **모두 -1.0** 반환 → ESP32 safe mode(80% 팬, 노랑 LED)
  - 계약 문서: llama-monitor `documents/` esp32-fan-controller.md §5.2 (동일)
- **FR-5.2** `GET/POST /api/external-fan` — POST: ESP32가 `{"fan_rpm", "led_r/g/b"}` 보고,
  GET: 대시보드 읽기. 헤더 상태 점(rpm 반영) 유지.

### 3.7 FR — REST API 계약 (**하드 요구: llama-monitor 경로·키 유지**)

외부 도구(ESP32, 다른 스크립트)가 기존 계약을 presuppose하므로
**기존 엔드포인트의 경로·메서드·반환 JSON 키는 그대로 유지**.

| 엔드포인트 | 메서드 | 반환 (유지) |
|---|---|---|
| `/` | GET | 대시보드 HTML |
| `/api/health` | GET | `{"status":"ok"|"stale","ts","gpu_available","servers_up","servers_total"}` (항상 200) |
| `/api/status` | GET | `{"ts","epoch","gpu":{...},"cpu":{...},"storage":{...}}` (미 준비 시 503) |
| `/api/servers` | GET | `{"ts","servers":[{...}...]}` — config 순서 |
| `/api/history` | GET | `[{"t","cpu","util","vram","ram"}...]` (≤240점 thinning 유지) |
| `/api/unload` | POST | `{"action":"stopped","port","status":"ok","container"}` |
| `/api/speed-test` | POST | `{"port","model","prompt_tps","decode_tps","total_ms","tokens",...}` |
| `/api/external-fan` | GET/POST | `{"rpm","led_r","led_g","led_b","last_ts"}` / POST: `{"status":"ok"}` |
| `/api/external-fan/temp` | GET | `{"gpu_temp_c","cpu_temp_c"}` |
| `/api/start` | POST | **신규** `{"action":"started","port","status":"ok"}` |
| `/api/profiles` | GET | **신규** `{"profiles":[...],"autolog":[...]}` |

- `/api/servers` 아이템 키 — 유지되는 키: `port, label, status, stage, up, model, version,
  active, error, stale, hang, ctx_tokens` + 신규: `running, waiting, kv_cache_pct,
  kv_cache_gib, kv_cache_used_gib, decode_tps, prefill_tps, spec_accept, ttft_ms,
  itl_ms, container, container_state`.
- 폐기: `keep` (Keep 버튼 없음), journal 계열 키 (`mtp_*`, `final_*`, `session_tokens`, `task_id`, `log_ok`...)

### 3.8 FR — UI (레이아웃 v3 계승 + 카드 교체)

- 시스템 4카드(CPU/GPU/RAM/Storage)·Trend·헤더: **llama-monitor와 동일**
- 서버 카드 구성:
  ```
  ┌──────────────────────────────────────────────────────────────────┐
  │ 8000   qwen3.8-27b-nvfp4            [Idle][Busy]   ↓Unload ↑Start │
  │ ┌────────────┬────────────┬────────────┬────────────┐           │
  │ │   Running  │  Decode    │  KV Cache  │ Spec Acc   │           │
  │ │     2 req  │  21.3 t/s  │  34.2%     │   36.3%    │           │
  │ └────────────┴────────────┴────────────┴────────────┘           │
  │ last: 1330 tok · 20.4 t/s · TTFT 0.82s · ITL 47ms               │
  │ 2026-12-02 19:30:12  ·  vLLM 0.31.0                              │
  └──────────────────────────────────────────────────────────────────┘
  ```
  - 스테이지 스테퍼: `Unloaded → Loading → Idle → Busy` (4단계; down은 DOWN 표시)
  - 3칸 stats: **Running req · Decode t/s · Waiting req**
  - latency 줄: **prefill t/s · pcache hit%** (TTFT/ITL 제거)
  - 메모리 추정: `mem: ~XX GB` + KV cache % (graph 아래)
  - 로딩 시간: 초 단위 (`Loading 23s / ~330s`)
  - 모델 로딩 완료 시 포트/모델명 **파란색**
  - Unload/Start 버튼 색 규칙 (실행 중 빨강/회색, stopped일 때만 Start 표시)
- **Profiles 패널** (신규): 서버 카드 아래, 프로필별 1행 — 이름 · 모델 · 서버 상태 점 · auto-load 배지

### 3.9 FR — 배포

- 포트: **5002** (현재 미사용 확인 2026-12-02)
- venv: `03_vllm-monitor/.venv` (flask waitress requests pyyaml)
- **systemd system service** `vllm-monitor.service` (User=joons, `Restart=always`, `RestartSec=3`)
  — 이 머신은 hermes-serve도 system service라 동일 체계
- 기동: `sudo systemctl enable --now vllm-monitor`
- 재기동: `sudo systemctl restart vllm-monitor` (pkill 금지)
- **wake proxy는 별도 서비스**: `vllm-wake-proxy.service` (02_vllm-wake-proxy)
  — 2026-12-04 분리, 독립 실행

### 3.10 FR — 문서

- `documents/README.md` (완료), `requirements.md` (본 문서),
  `metrics-format.md` (메트릭 계약), `PROGRESS.md` (체크포인트)
- llama-monitor의 documents 패턴과 동일하게 유지

---

## 4. 구현 방안

### 4.1 파일 구조

```
03_vllm-monitor/
├── app.py                 # Flask 앱 + 스레드 + REST API
├── config.yaml            # 서버 3개 + 포트/간격 설정
├── .venv/                 # python venv (flask waitress requests pyyaml)
├── app.log                # rotating
├── templates/
│   └── index.html         # 대시보드 (llama-monitor index.html 기반)
├── state/                 # (사용 안 함 — suppress 제거)
└── documents/             # 본 문서들
```

**2026-12-04 분리:** wake proxy는 `02_vllm-wake-proxy/`로 이동.
본 서비스는 WakeProxy 클래스, PROXY_MODE, suppress 로직, profiles_loop를 제거.

### 4.2 app.py 구조 (llama-monitor와 1:1 대응)

| 블록 | llama-monitor | vLLM-monitor |
|------|---------------|--------------|
| config load | `_merge(base, user)` | 동일 |
| `sample_gpu()` | nvidia-smi | **동일 (복사)** |
| `sample_cpu()` | /proc/stat + acpitz | **동일 (복사)** |
| `sample_storage()` | disk_usage | **동일 (복사)** |
| `sample_server_http()` | /health,/v1/models,/slots | `GET /health`, `/v1/models`, `/metrics` |
| `sample_server_inference()` | journal 정규식 파싱 | **삭제** → metrics 파서로 대체 |
| `sample_docker(container)` | 없음 | **신규** — `docker inspect` 상태/ExitCode |
| `build_server_sample()` | journal+API 종합 분류 | metrics+docker 종합 분류 (상태머신 5종) |
| `build_profile_sample()` | 없음 | **신규** — hermes config 감시 (읽기 전용, auto-load 없음) |
| `sampler_loop` | 2초 시스템 | 동일 (`system_metrics` 스레드) |
| `servers_loop` | 3초 서버 | **5초 metrics / 10초 health+models** (x=5초 상수, `vllm_status` 스레드) |
| `profiles_loop` | 없음 | **제거** (2026-12-04 — wake proxy 분리, suppress 제거) |
| `WakeProxy` | 없음 | **제거** (2026-12-04 — 02_vllm-wake-proxy로 이동) |
| routes | §3.7 표 | 동일 + start/profiles 추가 |

### 4.3 상태머신 (서버 카드)

```
docker 컨테이너 상태
├─ Exited(0)  → stopped   (수동 unload — 정상)
├─ Exited(≠0) → down      (크래시)
├─ Not found  → down
└─ Running
   ├─ /health 실패 → loading (모델 로딩 중)
   └─ /health 2xx
      ├─ running>0 → busy
      └─ running=0 → idle
```

### 4.4 (삭제) auto-load 알고리즘

**2026-12-04:** profiles_loop + suppress 로직 제거.
자동 로딩은 `vllm-wake-proxy.service`(02_vllm-wake-proxy)의 `ensure_container()`가 담당.
본 서비스의 `POST /api/start`는 수동 로딩용 `ensure_container()`를 호출.

### 4.5 metrics delta 계산 (servers_loop, 5초)

```
prev = METRICS_STATE[port]                  # {gen, prompt, acc, draft, ...}
curr = parse_metrics(text)
if curr.gen < prev.gen: prev = None         # 카운터 리셋(재기동) 감지
if prev:
    dt = now - prev.t
    decode_tps = (curr.gen - prev.gen) / dt
    ...
METRICS_STATE[port] = curr
```

### 4.6 UI 폴링

| 항목 | 주기 | 엔드포인트 |
|------|------|-----------|
| 시스템 카드 + Trend | 2s | `/api/status`, `/api/history` |
| 서버 카드 | 2s (브라우저) | `/api/servers` |
| 팬 상태 | 5s | `/api/external-fan` |
| Profiles 패널 | 5s | `/api/profiles` |
| 헬스(다운 배너) | 10s | `/api/health` |

### 4.7 config.yaml

```yaml
host: 0.0.0.0
port: 5002
sample_interval_sec: 2        # 시스템 샘플링
live_token_poll_sec: 5        # 서버 폴링 (x). metrics: x, health/models: 2x
profile_poll_sec: 5           # 프로필 감시 (정보 패널용)
history_points: 1800
hang_threshold_sec: 30        # running 지속 + 토큰 증가 0
stale_threshold_sec: 8
docker_timeout_sec: 30
http_timeout_sec: 6
log_level: INFO
log_max_bytes: 1048576
log_backup_count: 3
speed_test:
  enabled: true
  max_tokens: 128
  timeout_sec: 180
  secret: ""
hermes_home: /home/joons/.hermes

# port         = 공개 포트 (wake proxy 점유, 클라이언트 접속용)
#                본 서비스는 probe만 함 (직접 점유하지 않음)
# backend_port = vLLM 직접 바인딩 (0.0.0.0, probe 대상)
servers:
  - port: 8000                # 공개 포트 (wake proxy — Hermes/Cherry가 접근)
    backend_port: 8100        # vLLM 바인딩 (0.0.0.0, LAN 직접 접근 가능)
    label: qwen3.8-27b
    model: nvidia/Qwen3.8-27B-NVFP4
    container: vllm-spark-128gb-qwen38-27b
    launch: ~/scripts/sync-vllm-spark-128gb-qwen38-27b.sh
  - port: 8001
    backend_port: 8102
    label: qwen3.8-27b-fp8
    model: Qwen/Qwen3.8-27B-FP8
    container: vllm-spark-128gb-qwen38-fp8
    launch: ~/scripts/sync-vllm-spark-128gb-qwen38-fp8.sh
  - port: 8002
    backend_port: 8101
    label: gemma4-e4b
    model: google/gemma-4-E4B-it
    container: vllm-spark-128gb-gemma4-e4b
    launch: ~/scripts/sync-vllm-spark-128gb-gemma4-e4b.sh
```

**2026-12-04 변경:**
- 서버 2개 → 3개 (FP8 추가)
- `backend_port` 127.0.0.1 → 0.0.0.0 (LAN 직접 접근)
- `wake_timeout_sec` 제거 (wake proxy config.yaml로 이동)
- `auto_load` 제거 (profiles_loop 제거)

---

## 5. 인수 기준

### 본 서비스 (vllm-monitor)

- [x] `http://192.168.219.115:5002` — 시스템 4카드 + Trend + 서버 카드 3개 렌더
- [x] `/api/servers` — 8000/8001/8002 카드, 상태 분류 정확 (chat 중엔 busy, 유휴엔 idle, stop하면 stopped)
- [x] `POST /api/unload` → `docker ps`에서 소멸, 카드 stopped → `POST /api/start` → 재기동 성공
- [x] speed-test → tps 측정치 반환
- [x] `/api/external-fan/temp` — gpu_temp_c 정상 float, restart 후 30초 내 정상
- [x] `/api/external-fan` — ESP32 POST/GET 정상
- [x] 부팅 후 (시스템 리부트 시) vllm-monitor.service 자동 기동, 5002 응답

### wake proxy (vllm-wake-proxy) — 별도 서비스

- [ ] `:8000/8001/8002` 바인딩 확인 (wake proxy active)
- [ ] 모델 언로드 후 채팅 시작 → 자동 로딩 → 응답
- [ ] 레거시 컨테이너(`--port 8000`) 실행 중 → passive 상태 → 모델 언로드 후 재로딩 → active 복귀

### 통합

- [ ] Cherry Studio에서 `:8000` 또는 `:8100` 직접 접속 → 채팅 정상
- [ ] `load-vllm.sh status` → 상태 정확 (Loaded/Loading/Down)
- [ ] `unload-vllm.sh status` → 상태 정확

---

## 6. 리스크·주의

| 리스크 | 대응 |
|--------|------|
| vLLM 버전 업그레이드로 metrics 접두/이름 변경 | metrics-format.md에 버전 고정(vLLM 0.31.0) + 실측 값 문서화. 파서 실패 시 stale 표시 + 로그 |
| docker socket 권한 | User=joons는 docker group 소속 확인 |
| 세 모델 중 2개 동시 실행 시 통합메모리 부족 | gpu-mem-util 합산 ≤ 0.74로 설계 (0.47+0.20 또는 0.54+0.20). 8000+8001 동시 로딩 금지 |
| `docker inspect` 폴링 오버헤드 | 5초 주기(metrics) + 10초 주기(health/models), subprocess 2개 |
| Hermes config.yaml 동시 쓰기 | 읽기 전용(mtime 체크 후 load), 절대 쓰지 않음 |
| 레거시 컨테이너(`--port 8000`) | wake proxy passive 상태 → 모델 언로드 후 재로딩 시 스크립트값(PORT=8100) 적용 → active 복귀 |
| `--host 0.0.0.0` 보안 | LAN 신뢰망 가정. 외부망 노출 시 firewalld/ufw로 8100/8101/8102 차단 필요 |
| NVIDIA Sync 의존성 | **제거 완료** (2026-12-04). 스크립트 독립 실행 |
