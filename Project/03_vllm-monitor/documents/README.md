# vllm-monitor

AI TOP Atom (DGX Spark, GB10)에서 vLLM 컨테이너의 **추론 상태를 모니터링**하고
**수동 Load/Unload** 및 **외부 쿨링팬(ESP32) 연동**을 제공하는 대시보드 서비스.

| 항목 | 내용 |
|---|---|
| 문서 버전 | 2.0 |
| 작성일 | 2026-12-02 |
| 업데이트 | 2026-12-04 (wake proxy 분리) |
| 대상 | `/home/joons/Project/03_vllm-monitor/` |
| reference | `llama-monitor` (JoonHun/AI_Environment → `services/llama-monitor`) |

## R&R

| 항목 | 내용 |
|------|------|
| **역할** | LAN 대시보드(`:5002`) + 수동 Load/Unload + 외부 쿨링팬 API |
| **wake 없음** | 모델 자동 로딩은 `vllm-wake-proxy.service`(`:8000/8001/8002`)가 담당 |
| **suppress 없음** | Unload 후 채팅 시작 시 wake proxy가 자동 로딩 |

## 문서

| 문서 | 내용 |
|---|---|
| [requirements.md](requirements.md) | **주 문서** — 프로젝트 개요, FR, 구현 방안, 인수 기준 |
| [metrics-format.md](metrics-format.md) | **메트릭 계약** — vLLM 0.31 `/metrics` 실측 검증 |
| [PROGRESS.md](PROGRESS.md) | **진행 체크포인트** |

## 한줄 요약

`http://192.168.219.115:5002`에서 시스템(CPU/GPU/RAM/Storage) + 추세 +
**vLLM 서버 카드 3개**(8000 NVFP4, 8001 FP8, 8002 gemma4)를 볼 수 있다.
각 카드 = 1 컨테이너 = 1 모델로, **요청 수·KV 캐시·실시간 t/s·스펙뎁 채택률**을
한 화면에서 보여서 **추론 중인지 멈췄는지**를 즉시 판단한다.
**Load/Unload 버튼**으로 수동 로딩/언로드 가능.
**외부 쿨링팬(ESP32)** 과 REST API로 연동.

## 포트 구조 (2026-12-04 분리 이후)

```
클라이언트 (Hermes/Cherry/모바일)
    ↓ :8000 / :8001 / :8002
vllm-wake-proxy.service   ← 자동 로딩 (02_vllm-wake-proxy)
    ↓ :8100 / :8102 / :8101 (vLLM 직접 바인딩, 0.0.0.0)
vLLM 컨테이너

브라우저
    ↓ :5002
vllm-monitor.service      ← 본 서비스 (대시보드 + 제어)
    ↓ docker inspect, /health, /metrics (백엔드 포트 직접 probe)
vLLM 컨테이너
```

- **본 서비스는 공개 포트(8000/8001/8002)를 점유하지 않음**
- **probe는 백엔드 포트(8100/8102/8101)로 직접** — wake proxy 경유 시 모델 wake 유발
- **Load 버튼** = `ensure_container()` (docker start 또는 launch 스크립트)
- **Unload 버튼** = `docker stop`

## REST API (llama-monitor 계약 유지 + 추가)

| 엔드포인트 | 메서드 | 용도 |
|---|---|---|
| `/` | GET | 대시보드 HTML |
| `/api/health` | GET | liveness probe (항상 200) |
| `/api/servers` | GET | 서버별 상태 카드 (3개) |
| `/api/status` | GET | 시스템 메트릭 (GPU/CPU/RAM/Storage) |
| `/api/history` | GET | 추세 링버퍼 (Trend 차트용) |
| `/api/unload` | POST | `docker stop` (수동 언로드) |
| `/api/start` | POST | `docker start` 또는 launch 스크립트 (수동 로딩) |
| `/api/speed-test` | POST | 실추론 테스트 (wall-clock tps) |
| `/api/external-fan` | GET/POST | ESP32 팬 상태 보고/조회 |
| `/api/external-fan/temp` | GET | ESP32 팬 컨트롤러용 온도 소스 |
| `/api/profiles` | GET | Hermes 프로필 + 매핑 서버 상태 |

### 외부 쿨링팬 (ESP32) 계약

- `GET /api/external-fan/temp` — `{"gpu_temp_c": <float>, "cpu_temp_c": <float>}`
  - 샘플 stale(>30초) 시 **모두 -1.0** 반환 → ESP32 safe mode(80% 팬, 노랑 LED)
- `GET /api/external-fan` — `{"fan_rpm", "led_rgb", "last_ts", "online"}`
- `POST /api/external-fan` — ESP32가 `{"fan_rpm", "led_r/g/b"}` 보고

## 파일 구조

```
03_vllm-monitor/
├── app.py                 # Flask 앱 + 스레드 + REST API
├── config.yaml            # 포트 5002, 샘플링, 서버 3개
├── .venv/                 # Python venv (flask, waitress, requests, pyyaml)
├── app.log                # rotating log
├── templates/
│   └── index.html         # 대시보드 (llama-monitor index.html 기반)
├── documents/
│   ├── README.md          # 본 문서
│   ├── requirements.md    # 주 문서
│   ├── metrics-format.md  # 메트릭 계약
│   └── PROGRESS.md        # 진행 체크포인트
└── state/                 # (사용 안 함 — suppress 제거)
```

## 스레드 구조

| 스레드 | 이름 | 주기 | 역할 |
|--------|------|------|------|
| `system_metrics` | 2초 | GPU/CPU/RAM/Storage → `STATE` + `HISTORY` (시스템 카드 + Trend) |
| `vllm_status` | 3초 | docker+health+metrics per container → `SERVER_STATE` (서버 카드) |

## systemd

```ini
# /etc/systemd/system/vllm-monitor.service
[Service]
Type=simple
User=joons
WorkingDirectory=/home/joons/Project/03_vllm-monitor
ExecStart=/home/joons/Project/03_vllm-monitor/.venv/bin/python \
          /home/joons/Project/03_vllm-monitor/app.py
Restart=always
RestartSec=3
```

## 관련 서비스

| 서비스 | 포트 | 역할 |
|--------|------|------|
| `vllm-wake-proxy.service` | 8000/8001/8002 | 자동 로딩 (02_vllm-wake-proxy) |
| `vllm-monitor.service` | 5002 | 대시보드 + 수동 Load/Unload + 팬 API (본 서비스) |

## 변경 이력

| 날짜 | 변경 |
|------|------|
| 2026-12-02 | 최초 구현 (단일 프로세스, wake proxy 포함) |
| 2026-12-04 | wake proxy 분리 → `02_vllm-wake-proxy`. suppress 로직 제거. 서버 2개→3개. `--host 0.0.0.0`. NVIDIA Sync 의존성 제거. |
