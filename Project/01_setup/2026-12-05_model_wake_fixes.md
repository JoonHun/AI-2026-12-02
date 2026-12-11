# 2026-12-05 — Desktop 모델 선택 시 원치 않는 모델 로딩 3건 수정

**날짜:** 2026-12-05 (KST)
**대상:** AI TOP Atom (DGX Spark GB10, 192.168.219.115) — Windows Hermes Desktop → remote gateway(:9119) 채팅
**증상:** ① gemma 선택 시 nvfp4가 로딩됨 ② fp8 선택 후 채팅 시 모든 모델 로딩 시도 ③ 동시 로딩 결과 전부 death ④ gemma 채팅 HTTP 400 (tool choice)

---

## 1. 근본 원인 (실측 확정)

### ① / ② — Desktop의 `/api/model/info` context-length probe가 config default를 wake

재현 테스트 (모든 backend DOWN 상태에서):

```
$ curl -s -o /tmp/minfo.json -w "model/info http=%{http_code} time=%{time_total}\n" \
    --max-time 12 http://127.0.0.1:9119/api/model/info
model/info http=200 time=5.006324

$ docker ps
vllm-spark-128gb-qwen38-27b   Up 4 seconds        # ← 채팅 한 번도 안 했는데 nvfp4가 깨어남
```

- Desktop이 세션 시작/모델 pill 리세드 시 `getGlobalModelInfo()` → gateway `/api/model/info` 호출
  (`apps/desktop/src/app/session/hooks/use-model-controls.ts:363`)
- gateway는 **config default 모델**(`model.default` = nvidia/Qwen3.8-27B-NVFP4 @ 192.168.219.115:8000)의
  context length를 endpoint에서 probe → `detect_local_server_type` waterfall(`GET /version` 등)이
  **wake proxy(8000)에 첫 바이트**를 보냄 → wake proxy `ensure_container` 발동
- LAN IP(192.168.219.115)도 `is_local_server()`가 local로 판정 → waterfall probe 대상
  (`agent/process_transport.py:15`)
- probe-down 캐시가 `localhost` vs `127.0.0.1` vs LAN IP를 **각각 다른 키**로 두어
  down 판정이 공유되지 않아 재probe 반복 (`agent.log`에 동일 모델 probe-down 7회)
- 17:13에 8000/8001/8002가 8초 간격 순차 기동된 것도 같은 probe 사슬(세션 트래픽 없음은 agent.log로 확인)

### ③ — 동시 로딩 = GB10 unified memory 부족

3개 컨테이너 동시 기동 시 vLLM engine init 단계에서 전부 `loading → down` (journal/monitor 로그 확인).
`wake_lock`이 **포트 단위**라 cross-port 동시 wake를 막지 못함 (`02_vllm-wake-proxy/wake_proxy.py`).

### ④ — gemma launch 스크립트에 tool-choice 플래그 누락

```
❌ joons-gemma rejected the request and retrying won't help: HTTP 400:
   "auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set
```

gemma4 이미지(`vllm/vllm-openai:gemma4-cu130`)의 parser 등록 목록에서 올바른 parser 이름 확인:

```
$ docker run --rm --entrypoint python3 vllm/vllm-openai:gemma4-cu130 -c \
    "from vllm.tool_parsers import ToolParserManager; print(sorted(ToolParserManager.lazy_parsers.keys()))"
... 'gemma4' ...   # 34종 중 존재 확인 (vllm 0.1.dev21830+g8244d1c44.d20261015)
```

---

## 2. 수정 내역

### Fix 1 — probe down 캐시 키 통일 (agent 쪽)

**파일:** `/home/joons/.hermes/hermes-agent/agent/model_metadata.py`
**함수:** `_query_local_context_length()`

down 판정 캐시 키를 원본 `base_url` 대신 실제 probe 대상인 `_server_root(base_url)`
(IPv4 변환 + `/v1` strip)로 통일 → `localhost` / `127.0.0.1` / LAN IP가 같은 down
판정·캐시 entry를 공유하여 cold endpoint 재probe(= wake proxy로 바이트가 가는 횟수) 제거.

```python
def _query_local_context_length(model, base_url, api_key=""):
    probe_target = _server_root(base_url)

    return _memo_local_probe(
        (_strip_provider_prefix(model), base_url.rstrip("/")),
        lambda: _query_local_context_length_uncached(model, base_url, api_key=api_key),
        down=lambda: _local_endpoint_is_down(probe_target),  # was: base_url
    )
```

**테스트:** probe 스위트 `6 files, 82 tests passed, 0 failed in 1.2s (20 workers)`

### Fix 2 — probe 지점 검증 (추가 수정 불요로 판명)

Desktop이 모델 목록(picker)을 그릴 때 **접속 주소가 같은 custom provider만** probe하도록
제한된 로직이 이미 존재함을 확인:

- `hermes_cli/model_switch_providers.py` `_lap_custom_provider_rows()` →
  `probe_custom_providers=probe_all and _custom_rows_share_probe_endpoint(probe_key, row_key)`
- `hermes_cli/inventory.py:215` `build_model_options_payload` docstring:
  "Normal open probes only the current custom provider so offline saved endpoints don't
  block the picker; explicit refresh probes all"

→ ②의 "모든 모델 로딩"의 실제 주체는 Fix 1에서 확정한 `/api/model/info` **단일 default
probe**이고, 그게 3포트를 연쇄 기동한 것. picker 경로에 추가 차단은 불요.
(Desktop UI의 모델 목록 공급원 = config.yaml `providers:` 등록 — **현상 유지, 5번대로 미수정**)

### Fix 3 — wake proxy 독점 로딩 게이트 (동시 로딩 차단)

**파일:** `/home/joons/Project/02_vllm-wake-proxy/wake_proxy.py`

포트 단위 `wake_lock`과 별개로 **프로세스 전역 로딩 게이트** 추가:

- `try_begin_load(port, container)` / `release_load(container)` — `LOAD_LOCK`으로 보호되는
  단일 `_LOAD_HOLDER`
- `holder_is_loading(holder)` — holder 컨테이너가 running이고 backend `/health`가 아직
  open하지 않은 상태만 "로딩 중"으로 판정. stopped/unloaded/crashed는 물론 **이미 로딩이
  끝난 holder도 게이트를 점유하지 못함** (queue 영구 고착 방지)
- `holder_health_answers(holder)` — holder가 이미 loaded이면 대기자 없이는 즉시 통과
  (8000 idle 상태에서 새 wake가 막히지 않음)
- `WakeProxy._handle` wake 분기: 다른 모델이 로딩 중이면 ~5초 주기로 재확인하며 대기
  (SSE 클라이언트에는 `": keep-alive - another model loading"` 전송). 대기 상한은 기존
  `wake_timeout_sec`(600s)과 동일. 초과 시 503:
  `"another model is loading (<container> on port <port>); unload it on the monitor (5002) to load this one"`

**수동 unload 조건(사용자 요구):** waiter는 매회 own backend health + holder 상태를 다시
보므로, monitor 웹페이지(5002)에서 로딩 중이던 모델을 수동 Unload(`docker stop`)하면
다음 poll(~5s)에 게이트가 풀려 자기 모델을 기동. 기존 monitor의 `state/suppress_<port>`
(수동 unload 유지, `auto_load: False`) 정책과 무간섭 — wake는 wake proxy 단독, monitor는
표시+수동 control이라는 R&R 유지.

**테스트:** `/home/joons/Project/02_vllm-wake-proxy/test_wake_gate.py` — **6 passed**

```
$ cd ~/Project/02_vllm-wake-proxy && uv run --with pytest --with pyyaml --no-project \
    python -m pytest test_wake_gate.py -q
6 passed in 0.02s
```

- 게이트 배타성, 남의 slot release 불가
- stopped holder = not loading
- loaded holder(/health 200) = not loading (고착 방지)
- running + /health refused = loading
- **수동 unload → 게이트 해제 → 대기자 claim** 시나리오

### Fix 4 — gemma launch 스크립트에 tool-choice 플래그

**파일:** `/home/joons/Project/02_vllm-wake-proxy/sync-vllm-spark-128gb-gemma4-e4b.sh`
(= `/home/joons/Project/01_setup/sync-vllm-spark-128gb-gemma4-e4b.sh`와 동일본.
NVIDIA Sync는 wake-proxy config의 launch_script 경로인 **02 쪽을 실행**하므로 두 곳 모두 갱신.
`~/scripts/`에는 gemma 스크립트가 없음 — 이전 조사의 경로 오기 교정)

```diff
     --max-model-len 32768 \
-    --gpu-memory-utilization 0.20)"
+    --gpu-memory-utilization 0.20 \
+    --enable-auto-tool-choice \
+    --tool-call-parser gemma4)"
```

**테스트:** `bash -n` 통과 + 실 기동 검증 — 8002 proxy를 통해 chat completion 200:

```
$ curl -s http://localhost:8002/v1/chat/completions -H 'Content-Type: application/json' -d '{...}'
HTTP 200, content='안녕하세요! 저는 AI 어시스턴트입니다.'
```

---

## 3. 사후 검증 결과 (2026-12-05 20:40 완료)

**테스트 리소스 규칙(사용자 지시, 리소스 제약 고려):** flash-next(= 현 세션 실행 모델)를
내리지 않은 채로다른 모델의 완전 로드를 시도하지 않는다. 단일 로드만 허용(fp8/gemma는
flash 옆에서 단독 기동 가능, nvfp4는 flash unload 필요). 게이트 동작은 wake 성공
여부와 무관하게 **launch 횟수 + flash 무결성**으로 판정한다(PASS 기준 사용자 합의).

1. **Fix 1 E2E 통과** — gateway(16:27 구버전 메모리 코드 포함) 상태에서도 재현:
   cold `/api/model/info` 1회 = 컨테이너 기동 정확히 1회, 직후 같은 호출 5회(20초) =
   **재기동 0회** (5.0s→3.0s 응답으로 캐시 경로 확인). `journalctl` launch 카운트 1회.
2. **Fix 2** — 코드 검증으로 종결 (추가 수정 불요, §2-Fix2 참조).
3. **Fix 3 통과 (3중 근거)**
   - 단위: `test_wake_gate.py` 6 passed (게이트 배타성/loaded·stopped holder 해제/
     health refused=loading 판정/수동 unload→claim)
   - 실서버 직렬: fp8 loading 19:21:45→idle 19:23:31 (대기자 5명 adopted), gemma
     loading 19:28:06→idle 19:31:04 — **겹치는 loading 구간 0**, wake.log adopt 확인
   - 트리거(PASS 기준 합의): flash Up(112GB) 상태에서 8001 fp8 wake 요청 →
     컨테이너 launch **0회**, flash StartedAt 불변 → `PASS (launches<=1 & flash safe)`
     (3포트 동시 스텀에서도 launch ≤1, flash 무사)
   - NOTE: live service의 게이트 큐 로그(`waiting for ...`)는 journal stdout이
     root-only socket으로 나가 사용자가 못 보는 상태 — wake.log에는 안 씀
     (RotatingFileHandler 설정 위치 확인 필요, 기능에는 영향 없음)
4. **Fix 4 부분 통과** — launch 스크립트 플래그 적용, `bash -n` 통과. gemma 컨테이너가
   Exit(0) 정상 종료까지 확인(플래그 구문 오류 아님). **tool_calls 응답 실측은 미완**:
   nvfp4/gemma/fp8 완전 로드 검증은 flash unload이 필요한데 flash가 현 세션 실행
   모델이라 사용자 주도 모델 전환 시점(Desktop pill)에 1회 채팅으로 확인 예정.

## 3-1. 남은 후속 (별건, 사용자 결정 대기)

- **죽은 모델 wake 루프**: 컨테이너가 exit(1/0)로 죽은 뒤에도 클라이언트 바이트가
  들어오면 wake proxy가 매번 재기동을 시도 → OOM 반복(fp8이 20:00~20:40 사이 다수 재기동).
  게이트는 "동시"만 막고 "죽은 모델 재기동"은 못 막음. 제안: 동일 컨테이너 연속
  실패(exit code 1) N회 시 K초 쿨다운(백오프) 추가.

## 4. 수정 5·6 — 10분 주기 재probe 루프 차단 (2026-12-05 21:35, Fix A 승인 후)

### 4-1. 원인 확정
- 20:16~21:36 내내 fp8+27b가 **10분 주기(정확히 :x6:4x / :x8:2x)로 쌍 기동 → OOM Exit(1)** 반복.
  wake.log에 OK 라인 없음 = 실제 트래픽이 아니라 probe뿐.
- `~/.hermes/context_length_cache.yaml`에 **교차 오염 항목** 확인:
  `nvidia/Qwen3.8-27B-NVFP4@…8001`, `Qwen/Qwen3.8-27B-FP8@…8000`.
  원인 코드: `agent/model_metadata.py` `_resolve_endpoint_context_length()`(~1092행)의
  "단일 모델 서버는 이름 무관 채택" 로직 — vLLM은 1개 모델만 서빙하므로 8000 probe가
  FP8 키에 기록됨. 캐시 미스 모델은 매번 live probe → wake 트리거.
- 두 번째 결함: `_note_endpoint_blackholed()`가 `httpx.ConnectTimeout` 시 **host:port
  전체를 30초 blackhole**하는데, wake proxy는 TCP accept 후 bytes 대기라 항상
  ConnectTimeout → blackhole이 `_memo_local_probe` down-verdict 기록 경로까지
  차단(`_endpoint_blackholed` early-return)하여 down 캐시가 영구 불능, 우회 경로가
  재probe를 반복.
- 세 번째 용의자(미확정): gateway `prompt_turn.py:726` — prompt에 `@` 문자가 있으면
  매 turn `get_model_context_length()`를 agent.base_url(**localhost:8003**)로 호출.
  이 대화 세션이 `@`를 반복 사용하면서 fp8/gemma 쪽 경로를 건드렸을 가능성.
- probe 시점 로그: 20:18 / 21:15 / 21:21 ×2 (agent.log, `hermes_cli.web_server`).

### 4-2. 수정 5 — 캐시 정리 (데이터)
- 백업: `/home/joons/Project/01_setup/context_length_cache.yaml.bak-2026-12-05`
- 삭제: `NVFP4@…8001`, `FP8@…8000` (교차 오염 2건). 유지: 정상 NVFP4 2건 + FP8@…8001.
- 캐시는 매 호출 디스크 재로드라 gateway 재시작 불요, 즉시 반영.

### 4-3. 수정 6 — blackhole 조건부화 (코드)
- 파일: `~/.hermes/hermes-agent/agent/model_metadata.py`
  - `_note_endpoint_blackholed()` 진입부에 가드 추가: blackhole 기록 전에
    `_endpoint_is_up_now(base_url)` (신규 헬퍼)로 **맨 TCP connect만**시도 —
    bytes를 보내지 않으므로 wake를 깨우지 않음. live listener(wake proxy)면
    host-wide blackhole을 **기록하지 않고** down-verdict 캐시(_memo_local_probe)에 맡긴다.
    dead-but-routable(연결 자체가 타임아웃)은 예외 → 기존 blackhole 동작 유지.
  - 테스트: `tests/agent/test_endpoint_blackhole.py`에 2건 추가
    (`test_live_listener_does_not_blackhole`, `test_refused_listener_still_blackholes`,
    `_endpoint_is_up_now` patch로 결정론적).
- 검증: `scripts/run_tests.sh` — test_endpoint_blackhole **19/19 통과**(기존 17+신규 2),
  test_cold_endpoint_probe_suppression + test_model_metadata_local_ctx + test_model_metadata
  **162/162 통과**. lint clean.
- **적용 시점 주의**: 두 수정 모두 gateway(pid 435788, 16:27 시작) 재시작 전까지는
  그 프로세스 메모리 캐시에 반영되지 않음. 재시작 없이는 수정 6의 효과 미발동.
  현재 재시작 관찰 결과: 21:37 이후 10분 주기 기동 패턴 재발 여부는 관찰 창 종료 후 확정.
- NOTE: `journalctl -o short` 파이프가 awk 필드 정렬 때문에 간헐적으로 launch를
  누락함(같은 창에서 필드 위치가 다름) — 카운트는 `-o short` 고정 + 필드 $3로 통일.

## 5. 수정 7 — 죽은 모델 wake 백오프 (2026-12-06 01:03, 사용자 승인)

### 5-1. 경위 (10분 주기 재기동의 최종 판정)
- fix 5/6 반영 후에도 **10분 정각(:x0:2x) 27b 기동**이 계속됨: 22:00/22:10/.../00:20/00:30/00:40 전부 재현.
- 원조 llama-monitor 문서 §9("probe가 wake를 유발하는 함정")와 같은 클래스. 단 이번엔:
  - vllm-monitor는 이미 `backend_port`(8100/8102/8101)로만 probe → 무관 (app.py 주석: "probe the front, not the backend").
  - wake proxy는 **GET/bare-connect로는 절대 wake하지 않음**(POST 실바이트만 wake) — GET 5종 테스트로 확인.
- 트리거 귀속 실험: 23:45 Desktop+monitor 종료 → **관측 사상 첫 완전 고요**, 23:50 Desktop 재실행 → 즉시 재개.
  00:23 Desktop main model을 외부 AI로 변경 → **그럼에도 재발** (gateway/코드가 config의 NVFP4@8000을 계속 resolution).
- 결론: 클라이언트(Desktop 창 내부 어딘가)가 8000에 실바이트 POST를 10분마다 전송 → wake proxy가 정상 동작해 기동
  → GPU 점유자(flash 등) 존재 시 OOM Exit(1) → 다음 주기 재시도,의 루프. **POST 발화 지점은 미확정(보류).**
- 사용자 결정(00:47 승인): 추적 계속 대신 **죽은 모델 wake 백오프로 루프 자체를 차단**.

### 5-2. 구현
- 신규 `/home/joons/Project/02_vllm-wake-proxy/dead_model_backoff.py`
  - 컨테이너별 **연속 엔진사망 카운터**: ensure_container 성공 후 /health 미도달 + `Exit(≠0)` 확인 시 1회 계수.
    Exit(0)/missing은 계수 안 함(정상 종료·unload는 엔진사망이 아님).
  - 기본 **3회 연속 → 600초 wake 거부(503)**. config 키 `dead_model_fail_threshold` / `dead_model_cooldown_sec`.
  - /health 도달 시 카운터 리셋. 쿨다운은 `02_vllm-wake-proxy/state/backoff_<container>.json`에 영속
    (프록시 재시작에도 유지, 만료 마커는 자동 삭제).
- `/home/joons/Project/02_vllm-wake-proxy/wake_proxy.py`
  - wake 진입 전 + 배타 게이트 통과 후 2중 blocked 확인 → 쿨다운 중이면 503(모니터 Start 안내) + `wake REFUSED` 로그.
  - 로드 실패 시 `note_failure` + `wake FAILED` 경고 로그, 성공 시 `note_loaded`.
- `/home/joons/Project/03_vllm-monitor/app.py`
  - `/api/start`(수동 Start)가 `state/backoff_<container>.json` 삭제 → **수동 조작은 항상 백오프 우회** (R&R 원칙 유지).
- 서비스: `sudo systemctl restart vllm-wake-proxy vllm-monitor` (01:03:47, 사용자 실행 — 비로그인 세션의 systemctl은 polkit 거부).

### 5-3. 검증
- 단위: `test_dead_model_backoff.py` **8/8** + 회귀 `test_wake_gate.py` 6/6 = **14/14 통과**
  (`uv run --with pytest --with pyyaml --with requests --no-project python -m pytest ...`).
- 실서버: 신규 코드 가동(01:03:47) 이후 **launch 0건 / wake FAILED·REFUSED 0건** (01:24까지 관측).
  구 코드에서 00:20/00:30/00:40 정각마다 1건씩 재발하던 패턴 소멸. 컨테이너 3종 Exited 상태 유지, flash 무결.

### 5-4. 추적 결과 (2026-12-06 오전, Fix 8 로그로 확정)

`WAKE request from` 로그로 발화자 특정 완료. wake 트리거는 **POST가 아니라 GET 실바이트**였으며,
두 갈래로 나뉜다:

| 시각(12-06) | 포트를 연 주체 | 요청 | 결과 |
|---|---|---|---|
| 12:44:28~40 | 서버 로컬(Desktop이 연 `192.168.219.115:8000` 세션) | `GET /version /api/tags /v1/props /v1/models` 반복 | 27b(8000) wake → OOM Exit(1) |
| 12:54:29 | **`127.0.0.1`** (서버 내부 gateway) | flash 세션 turn(12:54:26 `busy→idle`) 직후 | 27b(8000) wake — 8003 세션인데 8000 기동 |
| 12:45:08~29 | `127.0.0.1` gateway | FP8 선택 시 `GET /api/tags /v1/props /v1/models` | fp8(8001) wake (사용자 의도대로 — 정상) |

결론: (a) Desktop 접속 시 config main model(NVFP4) resolution과 (b) 세션 turn 직후 gateway 내부
resolver가 **세션 모델과 무관하게 config 기본 모델 엔드포인트(8000)를 GET으로 probe** → wake proxy가
실바이트로 간주해 wake. 어젯밤 "Desktop 종료 시 정지, 실행 시 재개"와 정확히 일치.
GET probe도 wake시킬 수 있다는 기존 가정(`http=000` 무발생)은 **틀림** — 게이트 큐에서 대기하던
접속이 컨테이너 start를 트리거한다.

- [x] 10분 POST의 발화 지점 특정 → GET probe 두 갈래(위 표)로 확정. 증상 자체는 Fix 7 백오프로 무해화.
- [x] (선택) wake proxy `_handle` 로그 → Fix 8로 구현 완료(IP+요청라인, 본문 미기록).
- [x] 근원 수정 (1) GET-probe wake 제외 → **Fix 9로 구현 완료(12-06 오후)**.
      `_handle` 상단: 백엔드 정지 중 GET/HEAD 첫 바이트는 `ensure_container`를
      절대 호출하지 않고 즉시 503 + `probe DROPPED` 로그. 백엔드 Up이면 GET도
      평소대로 프록싱(무영향). 실트래픽(POST 등)은 기존 wake 경로 그대로.
      테스트 23/23(`02_vllm-wake-proxy/test_probe_never_wakes.py` 9건 신규).
      적용 완료(12-06 12:59:06 restart — 상세는 §6-2).
- [ ] (미확정) gateway/Desktop의 config 기본 모델 probe 경로 자체(위 표의 (a)(b))는
      잔존 — Fix 9로 무해화되었으므로 관찰 우선. 원다면 DevTools로 확인 가능.
- [ ] (선택) `model.context_length` pin으로 probe-down 로그 침묵 (config 변경은 사용자 판단).

## 6. 수정 8·9 — GET probe 발화자 확정과 probe-never-wake (2026-12-06 오후)

### 6-1. Fix 8 — wake 관측 로그 (발화자 확정)

기존 추적(§5)이 "POST 실바이트"로 가정했지만 서버 쪽에 wake 진입 로그가 없어
발화자를 못 잡았다. `wake_proxy.py` `WakeProxy`에 `_log_wake_source()`를 추가해
wake 진입 시마다 다음 한 줄을 `wake.log`에 남긴다(요청 본문은 기록하지 않음):

```
INFO: proxy 8000: WAKE request from 127.0.0.1: GET /v1/models HTTP/1.1 [Host: 127.0.0.1:8000]
```

재현 절차(사용자 수행, 12:43~12:46): monitor/Desktop 종료 → Desktop 재실행 →
FP8 선택 → flash 복귀. 결과 판독:

| 시각 | 발화자 | 요청 | 결과 |
|---|---|---|---|
| 12:44:28~40 | 서버 로컬(Desktop이 연 `192.168.219.115:8000` 세션) | `GET /version /api/tags /v1/props /v1/models` 반복 | 27b(8000) wake → OOM Exit(1) |
| 12:45:08~29 | `127.0.0.1` gateway | FP8 선택 시 동일 GET 시퀀스 | fp8(8001) wake — **사용자 의도, 정상** |
| 12:54:29 | `127.0.0.1` gateway | flash(8003) 세션 turn 직후(`busy→idle`) | 27b(8000) wake — 세션 모델과 무관 |

확정 사실 두 가지:
1. **GET 실바이트도 wake시킨다.** 어젯밤 "GET는 `http=000`이라 무해" 가정은 틀렸다 —
   프록시가 "첫 바이트면 wake"이므로 GET이든 POST든 바이트가 오면 `ensure_container`.
2. 세션/피커에서 flash를 골라도 **gateway·Desktop이 config 기본 모델(NVFP4@8000)을
   별개로 resolution**해 GET probe를 보낸다. 어젯밤 "Desktop 종료 시 정지/실행 시 재개"
   상관과 정확히 일치.

### 6-2. Fix 9 — GET/HEAD probe는 절대 wake하지 않는다 (근원 차단)

| 파일 | 변경 |
|---|---|
| `/home/joons/Project/02_vllm-wake-proxy/wake_proxy.py` | `WakeProxy._is_probe()` 신규 + `_handle()` 상단 분기 |
| `/home/joons/Project/02_vllm-wake-proxy/test_probe_never_wakes.py` | 신규 9건 |

동작 규칙:
- 백엔드 **Up**: 모든 요청(GET 포함) 평소대로 프록싱 — 기존 동작 무영향.
- 백엔드 **Down + GET/HEAD**: `ensure_container`를 호출하지 않고 즉시
  `503 Service Unavailable`(`model not loaded; GET probes never wake — press
  Start on the monitor (5002)`) + `probe DROPPED` 로그. (llama-monitor §9의
  GET-safe 규칙을 프록시 쪽에서 강제.)
- 백엔드 **Down + POST/PUT/PATCH**(또는 GET 뒤에 파이프라인 쓰기) : 기존 wake
  경로 그대로(게이트/백오프/adopt 전부 유지). POST 본문은 항상 첫 recv에 실려
  오므로 오탐 없음.

```python
# wake_proxy.py (발췌)
if self._is_probe(first):
    _log.info("proxy %s: probe DROPPED from %s — GET while stopped, no wake: %s", ...)
    self._send_503(client, "model not loaded; GET probes never wake — "
                           "press Start on the monitor (5002)")
    return
```

검증: `uv run --with pytest --with pyyaml --with requests --no-project python -m pytest
test_wake_gate.py test_dead_model_backoff.py test_probe_never_wakes.py -q` → **23/23**
(gate 6 + backoff 8 + probe 9). 런타임 실서버 GET 테스트는 flash(8003) 세션 보호를
위해 생략하고 unit으로 대체.

적용: **완료(12-06 12:59:06)** — 사용자가 `sudo systemctl restart vllm-wake-proxy`
수행, 신규 코드가 가동 중(`wake.log`에 `WAKE request`/`probe DROPPED` 라인이
실측 기록됨). 확인법: Desktop에서 NVFP4를 눌러보면 `wake.log`에
`probe DROPPED ... GET while stopped, no wake`가 뜨고 27b는 Exited 유지 → PASS.

남은 관찰 항목: gateway/Desktop의 config 기본 모델 probe 경로 자체는 잔존
(Fix 9가 무해화). 원치 않는 모델이 다시 로딩되면 `wake.log`의
`WAKE request from`(POST wake 발생)과 `probe DROPPED`(probe 차단)를 먼저 대조.

## 7. 수정 목록 총람

| # | 파일 | 내용 | 검증 |
|---|------|------|------|
| 1 | `agent/model_metadata.py` | down-verdict 캐시 키 = probe origin(`_server_root`) | 82/82 + E2E(cold 1회/재호출 0) |
| 2 | (없음) | Desktop은 선택 엔드포인트만 probe — 불요 판명 | 코드 근거 |
| 3 | `02_vllm-wake-proxy/wake_proxy.py` | 프로세스 전역 배타 로딩 게이트(직렬화+adopt+503) | unit 6/6, 실서버 직렬/adopt, 트리거 PASS |
| 4 | `~/scripts/sync-vllm-spark-128gb-gemma4-e4b.sh` | `--enable-auto-tool-choice --tool-call-parser gemma4` | Exit(0) 정상종료(400 재발) |
| 5 | `~/.hermes/context_length_cache.yaml` | 교차 오염 2건 삭제(백업 01_setup) | 즉시 반영 |
| 6 | `agent/model_metadata.py` | wake proxy 위장 ConnectTimeout의 host-blackhole 차단 | 19/19 + 162/162 |
| 7 | `02_vllm-wake-proxy/{wake_proxy.py,dead_model_backoff.py}`, `03_vllm-monitor/app.py` | 죽은 모델 wake 백오프(3회→600s, 수동 Start 우회) | 14/14 + 실서버 launch 0건 |
| 8 | `02_vllm-wake-proxy/wake_proxy.py` | wake 진입 시 `WAKE request from <IP>: <method path> [Host:]` 로그(본문 미기록) — 발화자 특정을 위한 관측성 | 14/14 회귀, syntax ok |
| 9 | `02_vllm-wake-proxy/wake_proxy.py`, `test_probe_never_wakes.py` | **GET/HEAD probe는 컨테이너 정지 중 wake 금지** — 즉시 503(`probe DROPPED` 로그). 실트래픽(POST/PUT/PATCH, GET+파이프라인 쓰기 포함)만 wake | 23/23 (gate 6 + backoff 8 + probe 9) |

## 8. 참고

- monitor는 probe 대상만 백엔드(`backend_port`)로 유지 (llama-monitor §9 함정 준수),
  `auto_load: False` / `/api/unload` suppression 유지. 단 fix 7 연동으로 `/api/start`가
  wake-proxy 백오프 마커를 삭제하는 최소 추가만 있음.
- `~/.hermes/config.yaml` 수정하지 않음 (providers 등록 = Desktop 모델 목록 공급원, 5번 현상 유지)
- probe-down 로그("defaulting to 256,000 tokens (probe-down)")는 fallback이며 오류 아님.
  침묵시키려면 `model.context_length` / per-provider `context_length` 설정 가능 (미적용)
