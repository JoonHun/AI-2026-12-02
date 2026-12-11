# PROGRESS.md

# vLLM-monitor — 진행 체크포인트

> 다음 세션에서 바로 이어서 작업하기 위한 상태 기록.
> **마지막 업데이트**: 2026-12-04 20:30 (폴링 5s/10s, UI 개선, 죽은 코드 제거)

---

## 1. 목표

`http://192.168.219.115:5002` — vLLM 컨테이너(qwen 8000 / FP8 8001 / gemma4 8002)
상태 대시보드 + 수동 Load/Unload + 외부 쿨링팬 API.

**2026-12-04:** 모델 자동 로딩(wake)은 `vllm-wake-proxy.service`(02_vllm-wake-proxy)로 분리.
본 서비스는 **상태 조회 + 수동 제어 + 팬 API**만 담당.

## 2. 완료 ✅

### 2.1 사전 검증 (2026-12-02)
- vLLM 0.31.0 `/metrics` 실측 캡처 (8000: 69KB, 8001: 54KB)
  - **`vllm:` 콜론 접두** 확인 (구버전 `vllm_`과 다름)
  - 게이지/카운터/히스토그램 전체 목록·라벨 검증 → metrics-format.md
  - 스펙뎁 실측: draft 255,698 / accepted 92,827 ≈ 36.3%
- 포트 5002 미사용 확인
- `hermes profile` 구조 확인: `~/.hermes/profiles/*/config.yaml` (아직 프로필 없음 → 감시 로직은 미생성 대응)
- `hermes fallback` CLI 존재 확인 (fallback 체인 = `hermes fallback add`)
- llama.cpp unload 체계 문서 통독 (wiki llama-monitor.md §9/§10/§11)

### 2.2 결정 사항
- **옵션 2 채택 (2026-12-02)**: idle 자동 unload **없음**. 수동 unload만. (사용 빈도 낮음)
- Keep 버튼/플래그: 폐기 (idle-unload 없음 → 무의미)
- Start 버튼 추가 (수동 재기동)
- REST API: 기존 llama-monitor 경로·키 **유지 하드 요구** + `/api/start`, `/api/profiles` 신규
- auto-load: 수동 unload는 suppress (수동 우선), 프로필 config mtime 변경 시 해제
- systemd: **system service** (`vllm-monitor.service`, User=joons) — hermes-serve와 동일 체계

### 2.3 코드 + E2E 검증 완료 (2026-12-02 오후)
- `app.py` (~900줄) · `config.yaml` · `templates/index.html` · `vllm-monitor.service` 작성
- **E2E 검증 전부 통과:**
  | 항목 | 결과 |
  |------|------|
  | GET /api/health · status · servers · history · external-fan/temp | ✅ 2/2 up, GB10·RAM 130.6GB 정상 |
  | POST /api/speed-test (8000) | ✅ 실제 추론 46 tok, **44.1 tps** |
  | POST /api/unload (8001) | ✅ stopped, suppress 설정 |
  | POST /api/start (8001, 컨테이너 missing) | ✅ **launch 스크립트** 경로로 재기동, ~4분 후 idle |
  | auto-load (임시 프로필 vllmtest) | ✅ suppress 유효 시 미기동 → config mtime 변경 시 **자동 기동** + autolog 기록 |
  | systemd (vllm-monitor.service) | ✅ enabled + active, 재기동 검증 |
- **중요 발견 — NVIDIA Sync cleanup**: Sync 앱(또는 launch 스크립트)은 종료 시
  `docker rm`으로 컨테이너를 **삭제**한다 → `docker start`만으론 복구 불가.
  ⇒ `ensure_container()`: 컨테이너 존재 → `docker start`, **없으면 launch 스크립트
  백그라운드 실행** (pgrep 이중 실행 가드). launch 스크립트는 `~/scripts/`에 배치
  (Qwen 공식 스크립트 + `--host 0.0.0.0`, Gemma4 커스텀 — 둘 다 Sync 앱과 동일 내용).
- **분류 수정**: 컨테이너 `missing` = 정상 stop(Sync cleanup) → `stopped`.
  `down`은 exit≠0 크래시에만.
- **상태 전환 로깅 추가** (`servers_loop`): loading 중 컨테이너 소실 등 이벤트가
  app.log에 기록되도록 (launch 스크립트 cleanup이 컨테이너를 지워 로그가 사라지는 문제 대응).
- **미해결 (참고)**: 자동 로딩 테스트 중 1회, 로딩 중 컨테이너가 원인 미상으로
  종료→삭제된 사례 발생 (OOM 로그 없음). 상태 전환 로깅 추가 후 재발 시 app.log로
  진단 가능. 재발 확인 필요.

### 2.4 문서 (`documents/`)
- `README.md` ✅
- `requirements.md` ✅ (개요/reference/요구사항/구현방안/인수기준/리스크)
- `metrics-format.md` ✅ (실측 검증 계약)
- `PROGRESS.md` — 이 파일

## 3. 다음 단계
1. ~~재부팅 후 vllm-monitor 자동 기동 확인~~ → **완료** (2026-12-04, 분리 후 부팅 검증)
2. ~~실제 Hermes 프로필 생성 시 auto-load E2E 재확인~~ → **해당 없음** (wake proxy 분리, suppress 제거)
3. 로딩 중 컨테이너 소실 1건 — 재발 여부 관찰 (app.log 상태 전환 라인)
4. **(선택)** Cherry Studio에서 `:8000` 또는 `:8100` 직접 접속 확인
5. **(선택)** `hermes fallback add` — 프로필 폴백 체인 구성
6. **wake proxy E2E 검증** (02_vllm-wake-proxy):
   - gemma4(8002) 언로드 → 채팅 → 자동 로딩
   - FP8(8001) 동일 테스트
   - 레거시 컨테이너(`--port 8000`) 언로드 후 재로딩 → wake proxy active 복귀
7. **`02_vLLM_monitering_back` 삭제** — 프로젝트 완료 확인 후

## 7. wake proxy 분리 (2026-12-04)

### 7.1 배경
- `app.py` 단일 프로세스에 WakeProxy + Flask 대시보드가 혼합 → R&R 불분명
- `ensure_container()` NameError 버그(453줄)로 자동 로딩 전체 사망
- 웹페이지(5002)와 wake proxy(8000/8001/8002)가 같은 프로세스 → 장애 전파

### 7.2 분리 구조

| 서비스 | 폴더 | 포트 | 역할 |
|--------|------|------|------|
| `vllm-wake-proxy.service` | `02_vllm-wake-proxy/` | 8000/8001/8002 | 자동 로딩 (WakeProxy + ensure_container) |
| `vllm-monitor.service` | `03_vllm-monitor/` | 5002 | 대시보드 + 수동 Load/Unload + 팬 API |

### 7.3 주요 변경

| 항목 | 이전 | 이후 |
|------|------|------|
| WakeProxy | app.py 내 스레드 | `02_vllm-wake-proxy/wake_proxy.py` 독립 서비스 |
| suppress | `state/suppress_<port>.ts` 파일 | **제거** (꺼진 모델은 항상 wake) |
| profiles_loop | auto-load + suppress 판정 | **제거** (읽기 전용 `/api/profiles`만 유지) |
| `ensure_container` NameError | `docker` 변수 미정의 → 자동 로딩 사망 | **수정** (453줄 `docker = sample_docker(...)` 추가) |
| vLLM `--host` | `127.0.0.1` (loopback) | `0.0.0.0` (LAN 직접 접근, Cherry Studio/모바일용) |
| NVIDIA Sync 의존성 | 스크립트 동일 유지 요구 | **제거** (스크립트 독립 실행) |
| 서버 수 | 2개 (8000, 8001) | 3개 (8000, 8001, 8002) |
| load/unload 스크립트 | 공개 포트(8000) probe | 백엔드 포트(8100/8102/8101) probe + 상세 주석 |

### 7.4 레거시 컨테이너 주의
- 현재 NVFP4 컨테이너는 `--port 8000 --gpu-memory-utilization 0.6`으로 실행 중
  (이전 수동 로딩 시 생성, 스크립트 변경 전)
- wake proxy가 8000 바인딩에 실패 → **passive** 상태
- 모델 언로드 후 재로딩 시 스크립트값(`PORT=8100`, `gpu-mem-util 0.47`) 적용
  → wake proxy가 8000을 정상 바인딩

### 7.5 미검증 항목
- [ ] gemma4(8002) wake E2E (언로드 → 채팅 → 자동 로딩)
- [ ] FP8(8001) wake E2E
- [ ] 웹페이지 Load/Unload 버튼 E2E
- [ ] Cherry Studio `:8000` / `:8100` 직접 접속
- [ ] `02_vLLM_monitering_back` 삭제

## 4. Wake Proxy (옵션 B) — 2026-12-02 22:10 [역사 기록]

**2026-12-04:** wake proxy는 `02_vllm-wake-proxy`로 분리.
본 섹션은 분리 전 설계·E2E 기록으로 보존.

**배경**: 옵션 2(수동만) 운영 중, "Hermes Desktop에서 chat 시작 시 자동 로딩"
요구 재확인. 기존 mtime 트리거는 chat 시작 신호가 없어 수동 unload 이후
자동 기동이 불가능했던 것으로 검토에서 결함 확정 (21:18 실측: 수동 unload
→ chat 중단 → 수동 Start).

**설계 (llama.cpp proxy 패턴 재활용)**:
- 각 모델 포트 앞에 **투명 TCP wake 프록시** (app.py 내 `WakeProxy` 스레드)
- 공개 포트 8000/8001 = 프록시, vLLM 백엔드는 `127.0.0.1:8100/8101` 바인딩
- 백엔드 down + 클라이언트 바이트 수신 → `ensure_container()` 발동 →
  `/health` OK까지 연결 유지 (기본 600초) → 요청 포워딩
- 백엔드 up → 즉시 raw pipe (SSE 스트리밍 무손실)
- 모니터 자체 probe는 **백엔드 직접** (프록시 경유 시 모델 wake 유발 —
  llama-monitor §9 함정). 프록시 passive(바인드 실패)면 공개 포트 probe
- wake 이력은 `AUTOLOG`(`proxy-wake:<ip>`)에 기록
- `auto_load: false` — mtime 기반 auto-load는 프록시가 대체

**launch 스크립트 변경** (`~/scripts/` + `01_setup` 백업):
- `--host 0.0.0.0` → `--host 127.0.0.1`, PORT 8000→8100 / 8001→8101
- ⚠️ **NVIDIA Sync 앱 등록 스크립트도 같은 내용으로 갱신 필요**

**E2E 결과 (2026-12-02)**:

| 케이스 | 결과 |
|--------|------|
| 프록시 경유 `/v1/models`, SSE 스트리밍 | ✅ |
| unload 후 공개 포트 요청 → wake → 로딩(266초) → 응답("성공") | ✅ |
| 상태 전환: stopped → loading → idle (app.log) | ✅ |
| autolog `proxy-wake:127.0.0.1, load_sec: 266` | ✅ |
| dual-mode: 8000 passive(legacy) + 8001 active 동시 정상 | ✅ |

**미완료**: Qwen(8000)은 아직 legacy 바인딩(공개 포트 직접 점유) — 프록시
passive로 동작 중. Qwen 컨테이너 재기동 시(새 스크립트로) 백엔드 8100으로
이전. **재기동 시 이 대화(=qwen 서비스)가 약 6분간 끊김** — 사용자 승인 대기.

## 5. 주의
- `vllm:` 접두 파서 — 버전 업그레이드 시 metrics-format.md 대조
- `docker inspect` subprocess 3초 주기 — timeout 5초, 예외 삼키기
- Hermes config는 **읽기 전용** (mtime 체크)
- **wake proxy는 별도 서비스** (`vllm-wake-proxy.service`, 02_vllm-wake-proxy)
  - 공개 포트(8000/8001/8002)는 wake proxy 전용
  - 모니터링 probe는 백엔드(8100/8102/8101) 직접
  - 컨테이너를 공개 포트에 직접 바인딩하는 legacy 실행은 wake proxy passive
  - suppress 없음 — 꺼진 모델은 다음 요청 시 항상 wake
- **NVIDIA Sync 의존성 제거** (2026-12-04) — 스크립트 독립 실행
- **`--host 0.0.0.0`**: vLLM 백엔드 포트가 LAN에서 직접 접근 가능
  (Cherry Studio, 모바일용). wake proxy 경유(8000/8001/8002)도 동시 가능

## 6. 3서버 구성 + FP8 (2026-12-03)

### 6.1 포트 재할당

| 공개 포트 | 모델 | backend | launch 스크립트 |
|----------|------|---------|----------------|
| 8000 | `nvidia/Qwen3.8-27B-NVFP4` (기본, 상시) | 8100 | `sync-vllm-spark-128gb-qwen38-27b.sh` |
| 8001 | `Qwen/Qwen3.8-27B-FP8` (on-demand) | 8102 | `sync-vllm-spark-128gb-qwen38-fp8.sh` (신규) |
| 8002 | `google/gemma-4-E4B-it` (on-demand) | 8101 | `sync-vllm-spark-128gb-gemma4-e4b.sh` (기존) |

**2026-12-04:** NVIDIA Sync 앱 제거 — 스크립트 독립 실행, `--host 0.0.0.0` 적용.

### 6.2 FP8 스크립트 — 공존 모드 메모리 제약

8000 NVFP4가 128GB 통합메모리의 0.60(≈73GiB)을 점유하는 상태에서 FP8을
**동시** 띄우려면:

| 플래그 | 값 | 이유 |
|--------|-----|------|
| `--gpu-memory-utilization` | 0.29 | NVFP4 점유 후 free ≈37GiB 안으로 |
| `--max-model-len` | 65536 | 남는 KV ≈3.2GiB → 262144는 8.33GiB 필요 (불가) |
| `--speculative-config` | 제거 | DFlash2 드래프트 ≈3.6GiB 추가, 공존 불가 |

- 단독 실행 시(8000 stop 후): `0.60` + `262144` + 스펙뎁 복원 가능
  (스크립트 헤더 주석 참고).
- **크래시 2회로 확인**: ① 0.60 → `Free memory 37 < desired 73GiB`,
  ② 0.29+262144 → `KV 3.17 < 8.33GiB (max_seq 262144)`.
- FP8 attention 경고: 체크포인트에 q/k scale 없음 → 1.0 사용
  (`uncalibrated q_scale` — 정확도에 미세 영향 가능, 체크포인트 성격상
  알려진 특성).

### 6.3 검증 (2026-12-03)

- `Qwen/Qwen3.8-27B-FP8` 다운로드 (공식 Qwen, quant_method=fp8 확인)
- 8001 wake 요청 → launch → 로딩(~4분) → **`FP8_ONLINE` 응답** ✅
- 3서버 동시: 8000 idle(KV 40.44GiB) · 8001 idle(KV 3.81GiB) · 8002 stopped
- `/api/servers` `kv_cache_gib` 자동탐지 — FP8은 3.81GiB로 정상 반영

### 6.4 버그 수정 — wake 첫 요청 빈 응답 (deque slice 대입)

- 증상: wake를 트리거한 **첫 요청**만 모델 기동 후에도 빈 응답(HTTP 52)
- 원인: `_handle`의 `AUTOLOG[:] = AUTOLOG[-5:]` — `AUTOLOG`은 `deque`이라
  slice 대입 불가 → handler 스레드 예외 종료 (`TypeError`). 이후 요청은
  fast-path라 정상.
- 수정: 해당 라인 제거 (`deque(maxlen=10)`이 이미 크기 제한)
- 확인: monitor 재시작 → FP8 stop → wake 요청 1회로 로딩+응답 완주 검증

## 8. 폴링 구조 + UI 개선 (2026-12-04 오후)

### 8.1 폴링 구조 변경
- **이전**: 3초마다 health + models + metrics 전부
- **이후**: `live_token_poll_sec: 5` (x=5초 상수)
  - metrics: **x (5초)** 매 tick
  - health + models: **2x (10초)** 매 2 tick
- `build_server_sample(srv, with_metrics=True, with_health=True)` 파라미터화
- `sample_server_http(srv, with_metrics=True, with_health=True)` 파라미터화
- vLLM 컨테이너 로그로 폴링 주기 실측 검증 (5초 metrics, 10초 health/models)

### 8.2 UI 개선
| 항목 | 이전 | 이후 |
|------|------|------|
| 상태 pill | idle/busy (2단계) | **Unloaded/Loading/Idle/Busy** (4단계) + Down |
| stats | 4칸 (Running·Decode·KV%·Spec) | **3칸** (Running·Decode·Waiting) |
| latency 줄 | prefill·pcache·TTFT·ITL | **prefill + pcache만** |
| 로딩 시간 | 분 단위 (0.4m/~5m) | **초 단위** (23s/~330s) |
| 메모리 | 없음 | **mem: ~60 GB** 추정 표시 |
| vLLM 버전 | 표시 | **제거** (정보 가치 없음) |
| stopped 문구 | "container stopped — Start to reload" | **제거** |
| 로딩 완료 | 기본 흰색 | **파란색** (포트+모델명) |
| "since Xs ago" | 표시 | **제거** |
| 카드 3개 | 1개/행 | **3개/행** (grid-cols-3) |
| KV cache % | 그래프 위 | **그래프 아래** (mem 줄) |

### 8.3 죽은 코드/변수 제거
| 항목 | 위치 | 사유 |
|------|------|------|
| `_stop_container()` | app.py | 안 쓰이던 함수 |
| `AUTOLOG` deque | app.py + index.html | append 안 되던 변수 |
| `METRICS_LAST` dict | app.py | metrics 매 tick 폴링 → 캐시 불필요 |
| `wake_timeout_sec` | DEFAULTS | monitor에 해당 안 되는 설정 |
| `suppressed` badge | index.html | 반환 안 되는 값 |
| `autolog` 표시 | index.html | 항상 빈 리스트 |
| `status_ts` tracking | app.py | UI 제거 후 불필요 |
| 주석 "3s" → "5s" | app.py, index.html | 폴링 주기 반영 |

### 8.4 서비스 상태
- `vllm-monitor.service` active, 200 OK
- 서버 3개: 8000 idle, 8001 stopped, 8002 stopped
- wake proxy: 8000/8001/8002 active
