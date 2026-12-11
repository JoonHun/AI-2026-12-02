# Basalt 엔진 — DGX Spark(GB10) 관련 자료 정리

작성일: 2026-12-11 (KST)
목적: vLLM 대체/병행 후보로 Basalt의 GB10 지원 현황, 실측 수치, 커뮤니티 반응을 정리한다.
대상 머신: AI TOP Atom (Gigabyte GB10, 128GB 통합 메모리, sm_121, Arm64)

---

## 1. Basalt 개요

- 개발자: Jesús Gulfo (`jesdga95/basalt`), MIT 라이선스, C++ 단일 바이너리
- 전략: Strata 포크에서 시작, Infernix·llama.cpp·NInfer 커널 차용 (THIRD_PARTY_LICENSES 참조)
- 특징: VRAM에 안 들어가는 MoE 전문가(experts)를 시스템 RAM에 상주, OpenAI/Anthropic API, 웹 UI, 문법 강제 구조화 출력, MTP/DFlash2 드래프터 기본 켬
- 벤치마크 공식 수치는 RTX 5090 기준이 주(개발자 자체 발표) — Spark 수치는 아래 3절의 실측 자료만 존재

## 2. Spark 지원 타임라인 (공식)

| 날짜 | 사건 | 출처 |
|---|---|---|
| 11월 중순 | 개발자가 Spark 없음 → SSH 지원자 모집 | GitHub issue #618 |
| 11-21 | 커뮤니티 포크(dingzhao100)가 Flash-Next MoE 최초 구동 + UMA 메모리 수정 | NVIDIA 포럼 |
| 11-25 | Spark 지원 main 병합 (#681) | issue #618 클로징 코멘트 |
| 11-28 | **v0.6.0 정식 릴리스: DGX Spark 지원, linux-arm64 아카이브, NEON CPU 커널** | 릴리스 노트 |
| 12-06 | issue #1048(타인 포크 업스트림 요청) "0.6.0부터 이미 지원"으로 클로징 | GitHub |

공식 아카이브/빌드 조건: CUDA 13, GCC 13+, CMake 3.24+, Armv8.2 dotprod. 사전 빌드는 glibc 2.38+ (Ubuntu 22.04 불가, 24.04 OK).

## 3. GB10 실측 수치 (소스별 — 수치가 서로 다르므로 출처별로 정리)

### 3-1. 공식 커뮤니티 벤치 (`basalt-bench --community`, 12-11 기준 GB10 3건)

| 제출자 | 양자화 | Prefill 16K | Prefill 64K | Decode combined |
|---|---|---|---|---|
| andreazauli (12-04) | IQ1_S | 2,076 | 2,121 | 121.5 |
| thisvip2 (12-02) | NVFP4 | 2,433 | 2,552 | 101.6 |
| HyacinthLo (12-02) | NVFP4 | 2,496 | 2,607 | 99.2 |

※ 행별 모델명이 페이지 추출본에 노출되지 않음(양자화만 표시). 참고용.

### 3-2. NVIDIA 포럼 — Flash-Next MoE 최초 구동 (dingzhao100, 11-21)

- 문제: 그대로 실행 시 `cudaMemGetInfo`가 페이지 캐시까지 사용 중으로 잡아 전문가 계층 배정치가 13.73GiB로 잘못 계산 → 시작 거부. OS는 118GiB 가용.
- 수정: `MemAvailable` 기반으로 약 40줄 패치 → 전문가 24,576개 전부 VRAM 상주(63.3GiB, SSD 읽기 0), 68.4GiB 7.5초 로드
- 단일 스트림 디코드: 채팅 59.8 / 코드 83.6 / 에이전트 79.2 tok/s (8K~262K 컨텍스트 차이 거의 없음)
- **vLLM A/B (같은 머신, 동일 프롬프트, end-to-end):**

| 스트림 | Basalt | vLLM (MTP=3) | 배율 |
|---|---|---|---|
| 채팅 1개 | 52.4 | 19.7 | **2.66x Basalt** |
| 채팅 4개(긴 글) | 74.2 | 44.7 | 1.66x Basalt |
| 코드 1개 | 71.5 | 33.1 | 2.16x Basalt |
| 코드 4개(짧은 글) | 74.7 | 114.5 | **0.65x → vLLM 승** |
| 에이전트 4개(짧은 글) | 54.3 | 87.0 | **0.62x → vLLM 승** |

- 글쓴이 결론: "단일·저동시는 약 2배, 4동시 짧은 출력은 순수한 vLLM 승리. 전체 합산 54~75 tok/s는 LPDDR5X 대역폭 한계에 근접." (vLLM 연속 배치의 승리 지점)

### 3-3. NVIDIA 포럼 — 두 번째 실측 (lior.m, 11-24, **Gigabyte AI TOP ATOM GB10 = 우리와 같은 기종**)

- 구성: Flash-Next NVFP4-DQ6_K + int8 KV, 262K, --parallel 4
- 속도: 코드 77.6 / 산문 60.5 / 롱코드 99.9 tok/s, 드래프트 수용률 ~74%
- 기존 레인 대비 디코드 +39~41%, 208개 도구 호출 시나리오 품질 게이트 91/91/91 동일(품질 무손실 교체)
- 질문: UMA 메모리 수정이 upstream에 들어가는지 (포크 전용 여부)

### 3-4. agostino-code/basalt-spark-recipes (포크 + 설치기 + 검증 레시피 저장소)

- 설치기 `install-basalt.sh --model qwen|hy4`: 포크 빌드(~10분) + 팩 다운로드(1~3시간) + 스모크 테스트
- Flash-Next NVFP4-DQ6_K 팩 122.6GiB, 로드 68.4GiB/54.1초
- Prefill 1,797~2,083 tok/s (64K~252K 전 구간), Decode **56.7~57.7 tok/s 전 컨텍스트 깊이에서 일정** (4K에서 68.9)
- 품질: PPL 3.3032 (기준 3.2733), KLD 0.06246, top-1 91.68% — 팩 카드 수치 재현
- **함정 기록**: 262K 풀창구 4개 동시는 버티지 못함(621.7초, 스왑 8GB, 디코드 0.4~34.9까지 붕괴) → "4슬롯 트랩" 문서화
- Hy4-Flash(224B/활성 12B)도 단일 Spark에서 구동 기록 (0.5.7 기준 222K 프롬프트 270초)

## 4. GB10 특유의 기술 쟁점 (공식 docs/arm64.md + GitHub 이슈)

1. **통합 메모리 회계**: GB10 드라이버는 MemFree를 GPU 가용 메모리로 보고 → 페이지 캐시가 "사용 중"으로 잡힘. Basalt는 MemAvailable로 보정하지만(0.5.7 이후 main 포함), 초기 포크들은 여기서 줄줄이 실패. `--vram-reserve-mib`/`--ram-reserve-mib` 명시 필요.
2. **전문가 계층 이중 계산 OOM**: GPU/RAM을 별도 풀로 계획해 121.6GiB 머신에 131.9GiB 배정 → 로드 실패. PR #2157(GB10 실검증)이 수정.
3. **외국어 스크립트 누수 (issue #1638)**: NVFP4 팩에서 Qwen4/Flash-Next 생성 중 CJK·아랍·키릴 문자 파편이 튀는 현상 신고. **신고자가 GB10(sm_121) v0.7.0/0.7.1 + 공식 Qwen4-35B-A3B-NVFP4 팩** — 우리가 vLLM에서 겪는 한자 누수와 같은 증상계.
4. 속도 저하 신고 #1629: Qwen4 구동 중 180→80 tok/s 급락 (12-06 기준 진행 중).
5. Arm64 제약: EXL3 팩 거부, MXFP4 전문가는 GPU 필수, NEON 커널은 x86과 비트 동일 출력 보장 없음(그리디 토큰 차이 가능).
6. 발열: 전문가가 CPU에서 돌면 코어 풀로드 → 한 사용자는 8코어 96도 도달 경험(Lamplight 글).

## 5. 사람들 반응 (Reddit 등)

**긍정**
- 0.6.0 릴리스 스레드(r/LocalLLaMA): "Basalt 열렬한 팬... Spark에서 어떻게 돌아가는지 궁금" / ERNIE을 단일 Spark에서 돌려본 경험 질문 다수
- "Basalt so fast I'm going mad!" (5070 Ti): 설치 직후 극찬
- "Strata slowed down, so I switched to Basalt": Strata 대비 10배, "Blackwell에선 RTX 5xxx 쓰는 사람 치고 Basalt가 Strata보다 낫다는 걸 모르는 사람 없음"
- Strata vs Basalt 비교글: 생성 중 끊김·스테올 없음, RAM 덜 먹음, 신뢰성 우위
- vLLM 대비 체감: 일본 note.com 실측기 — "해외 커뮤니티에서 Basalt+NVFP4가 몇 배 빠르다는 피드백 받았다"

**부정/유보**
- "조금 번잡하다(cumbersome)": 실행 순서 조율, 사전 준비가 필요하다는 불만 (0.6.0 스레드)
- 단일 Spark만 지원 (2대 연결 미지원, 당시 기준)
- 4동시 짧은 출력 where vLLM 우위 (포럼 A/B, 글쓴이 스스로 인정)
- #1638 외국어 누수, #1629 속도 저하 등 초기 릴리스 품질 이슈 진행 중
- 개인 개발자 단일 의존: 패치·팩이 포크(agostino-code, dingzhao100 등)에 의존하는 구간 존재

## 6. 소스 간 차이 정리 (비교 후 판단용)

| 쟁점 | 공식 자료 | 커뮤니티/포럼 | 차이 해석 |
|---|---|---|---|
| Spark 디코드 속도 | GB10 커뮤니티 3건: 99~121 tok/s (combined) | 포럼/레시피: 단일 스트림 57~100 tok/s | combined(동시 다요청 합산) vs 단일 스트림이라 직접 비교 불가. 모델·양자화도 행마다 다름 |
| Prefill | GB10: 2.0~2.6K tok/s | 레시피: 1.8~2.1K tok/s | 같은 수준, 상호 검증됨 |
| vLLM 대비 | (공식 벤치는 5090만) | 포럼 A/B: 단일 2배 / 4동시 짧은 글은 패배 | 유일한 동일 머신 A/B. 글쓴이도 "일반화 2배 아님" 명시 |
| 메모리 계획 | arm64.md: MemAvailable 사용 "정상 동작" | 포럼: 초기 포크는 cudaMemGetInfo 함정 다수 | 0.5.7~0.6.0 사이 main에 수정 반영된 것이 원인. 버전 확인 필수 |

## 7. 우리 환경에 주는 의미

- lior.m 실측 기종이 **AI TOP ATOM 그 자체** → 동일 구성(NVFP4-DQ6_K + int8 KV) 재현 가능성 높음. 현재 vLLM 8003(Flash-Next) 대비 단일 스트림 디코드 2배 내외 기대.
- 단, 우리 wake-proxy·monitor 체계는 docker 컨테이너 전제 → Basalt를 붙이려면 별도 systemd 서비스 + monitor adapter 검토 필요 (R&R: monitor는 컨테이너 상태만 봄).
- 동시 사용자 1~2명 중심이면 Basalt 유리, 에이전트 병렬 다요청은 vLLM 유지가 합리적 (포럼 A/B의 패배 지점).
- 한자/CJK 누수 이슈(#1638)는 vLLM 쪽 공식 버그와 별개로 Basalt에도 존재 — 전환 전 자사 프롬프트로 검증 필요.
- 4×262K 풀창구 동시는 스왑 붕괴 → 슬롯 수·컨텍스트는 레시피 문서대로 제한.

## 8. 참고 링크

- 저장소: https://github.com/jesdga95/basalt
- 사이트: https://basalt.jgulfo.com/ (llms.txt, 커뮤니티 벤치 /community/)
- Arm64/Spark 문서: docs/arm64.md (저장소)
- NVIDIA 포럼 최초 구동기: forums.developer.nvidia.com/t/389794
- Spark 레시피 저장소: https://github.com/agostino-code/basalt-spark-recipes
- 관련 이슈: #618, #681, #1048 (Spark 지원), #2157 (통합 메모리 OOM), #1638 (스크립트 누수), #1629 (속도 저하)
- 릴리스: v0.6.0 (2026-11-28, Spark), v0.7.0 (Qwen4-35B-A3B, vLLM식 연속 배치)
- Reddit: r/LocalLLaMA — "Basalt 0.6.0: DGX Spark...", "Basalt so fast I'm going mad!", "Strata vs Basalt", "Strata slowed down..."
