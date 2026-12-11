# metrics-format.md

# vLLM `/metrics` 파서 계약 (실측 검증)

> 2026-12-02, **실제** vLLM 0.31.0 컨테이너
> (`nvcr.io/nvidia/vllm:26.10.pre1-py3`, `vllm/vllm-openai:gemma4-cu130`)
> 8000(Qwen3.8-27B-NVFP4)·8001(gemma-4-E4B-it) 포트에서 `/metrics` 응답
> (69,245 B / 54,120 B)를 캡처하여 메트릭 이름을 검증했다.
> 캡처 원본: `/tmp/metrics8000.txt`, `/tmp/metrics8001.txt` (일회성)

## ⚠️ 1. 접두 규칙 — vLLM 0.31은 `vllm:` (콜론)

vLLM 0.31.0은 Prometheus 메트릭 이름에 **콜론 접두**를 쓴다.
구버전의 `vllm_` (언더스코어)와 다르므로 파서는 `vllm:` 접두를 전제로 한다.

```
vllm:num_requests_running{engine="0",model_name="nvidia/Qwen3.8-27B-NVFP4"} 0.0
```

공통 라벨: `engine="0"`, `model_name="<HF 레포명>"`
(일부 메트릭만 `position`, `reason`, `sleep_state`, `source` 추가 라벨)

## 2. 게이지 (live 상태 — 카드 1차 소스)

| 메트릭 | 의미 | 카드 필드 |
|--------|------|-----------|
| `vllm:num_requests_running` | 현재 실행 중 요청 수 | `running` (busy/idle 판정) |
| `vllm:num_requests_waiting` | 큐 대기 요청 수 | `waiting` |
| `vllm:num_requests_waiting_by_reason{reason}` | 대기 사유 (`capacity`/`deferred`) | 상세 |
| `vllm:kv_cache_usage_perc` | KV 캐시 사용률 (0~1) | `kv_cache_pct` (= ×100), `kv_cache_used_gib` (= pct × 총용량) |
| `vllm:engine_sleep_state{sleep_state}` | awake/weights_offloaded/discard_all (sleep 모드용) | 참조 |
| `vllm:cache_config_info{...}` | 캐시 구성 정보 게이지 | 미사용 |

> idle 판정: `num_requests_running == 0` (waiting 포함 고려 시 `running+waiting==0`)
> busy 판정: `num_requests_running > 0`
> KV 캐시 **총 용량**은 vLLM 메트릭에 없음 → 시작 로그 줄 `Available KV cache memory: N GiB`
> 파싱 (컨테이너 시작당 1회, `State.StartedAt` 키로 캐시; config.yaml `kv_cache_gib`으로
> 오버라이드 가능) → `kv_cache_gib`. UI 표시: `18.24 / 40.44 GiB · 45.1%`.

## 3. 카운터 (lifetime 누적 — delta로 윈도우 값 산출)

| 메트릭 | 의미 | 계산 |
|--------|------|------|
| `vllm:prompt_tokens_total` | 입력 토큰 누적 | prefill t/s = Δ/Δt |
| `vllm:generation_tokens_total` | 생성 토큰 누적 | **decode t/s = Δ/Δt** |
| `vllm:prompt_tokens_cached_total` | prefix 캐시로부터 절약된 토큰 | 참조 |
| `vllm:prefix_cache_queries_total` / `..._hits_total` | prefix 캐시 query/hit | 히트율 = Δhits/Δqueries |
| `vllm:external_prefix_cache_*` | 외부(KV 공유) 캐시 — 이번 구성에서 0 | 미사용 |
| `vllm:spec_decode_num_draft_tokens_total` | 스펙뎁 드래프트 토큰 누적 | 분모 |
| `vllm:spec_decode_num_accepted_tokens_total` | 스펙뎁 채택 토큰 누적 | **채택률 = Δacc/Δdraft** |
| `vllm:spec_decode_num_drafts_total` | 드래프트 스텝 수 | 참조 |
| `vllm:spec_decode_num_accepted_tokens_per_pos_total{position}` | 위치별 채택 | 상세(미노출) |
| `vllm:num_preemptions_total` | 선점 횟수 | 경고 지표 |
| `vllm:request_success_total` | 성공 요청 수 | 최근 완료 카운트 |
| `vllm:tool_call_parser_invocations_total` | 도구콜 파싱 횟수 | 참조 |

**리셋 감지:** 컨테이너 재기동 시 모든 카운터 0 리셋 →
`curr < prev`이면 이전 샘플 버리기 (delta 0).

실측 예 (8000, 2026-12-02): draft=255,698 / accepted=92,827 → 누적 채택률 ≈ 36.3%
(위치별: pos0 27,240 → pos6 5,223, 지수 감소 — dflash 정상 분포)

## 4. 히스토그램 (latency — `_sum/_count`로 평균 계산)

| 메트릭 | 의미 | 카드 필드 |
|--------|------|-----------|
| `vllm:time_to_first_token_seconds` | TTFT | `ttft_ms` = Δsum/Δcount × 1000 |
| `vllm:inter_token_latency_seconds` | ITL (토큰 간 지연) | `itl_ms` |
| `vllm:request_prefill_time_seconds` | 요청 prefill 시간 | 상세 |
| `vllm:request_decode_time_seconds` | 요청 decode 시간 | 상세 |
| `vllm:request_inference_time_seconds` | 요청 전체 추론 시간 | 상세 |
| `vllm:request_queue_time_seconds` | 큐 대기 시간 | 상세 |
| `vllm:request_time_per_output_token_seconds` | 출력 토큰당 시간 | decode t/s 교차 검증 |
| `vllm:request_generation_tokens` | 요청별 생성 토큰 분포 | 상세 |
| `vllm:request_prompt_tokens` | 요청별 입력 토큰 분포 | 상세 |
| `vllm:iteration_tokens_total` | 이터레이션별 토큰 | 미사용 |

> 최근 완료 요약("last:" 행)은 히스토그램 `_count` 증가 분의 `_sum` delta로
> 마지막 N요청 평균 근사. (llama.cpp의 per-task 완결 라인과는 다름 —
> vLLM은 per-request 로그가 metrics에 없음)

## 5. HTTP 레벨 (참조용 — vLLM 자체 metrics 아님)

| 메트릭 | 의미 |
|--------|------|
| `http_requests_total{...}` | 서버 수신 요청 (API probe 포함) |
| `http_request_duration_seconds` / `..._highr_seconds` | 처리 지연 분포 |

> 모니터의 `/health`·`/metrics` 폴링이 여기에 잡히지만 **추론 지표에는
> 영향 없음** (vllm: 카운터는 추론 요청만 증가).

## 6. 미노출 (llama.cpp journal에 있던 항목의 vLLM 대응 없음)

| llama.cpp journal 항목 | vLLM 대응 | 처리 |
|------------------------|-----------|------|
| `n_gen` (실시간 누적 생성 토큰, per-task) | 없음 (running 게이지만) | running>0 + delta로 근사 |
| per-task `prompt eval time`/`eval time` 완결 라인 | 없음 | 히스토그램 평균으로 대체 |
| `truncated` (길이 컷) | 없음 | 미노출 |
| 슬롯별 컨텍스트 크기 (`release: n_tokens`) | `kv_cache_usage_perc`로 대체 | — |

## 7. 폴링 주기와의 관계

- 서버 폴링: **3초** (config `live_token_poll_sec`)
- decode t/s 윈도우 = 3초 (llama.cpp의 `tg_3s`와 동격)
- hang 근사: `running>0` 지속 + `generation_tokens` 증가 0 **30초** (config `hang_threshold_sec`)
