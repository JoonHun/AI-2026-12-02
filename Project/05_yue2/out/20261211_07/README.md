# 가슴만 알죠 — 실음원 전사 GP5 (07 라운드)

날짜: 2026-12-11 (KST) · v2 (2026-12-11): LEAD 기타 분리 규칙 업데이트

## 요청
"음악은 맘에 들어 근데 악보는 다르네." → 악보를 **맘에 든 그 음원(gaseum_acestep.mp3)** 기준으로
다시 전사. LLM으로 리듬/코드/멜로디를 만들지 않고 전부 실측 데이터의 결정적 변환 (스킬 audio-to-score-pipeline).

## v2 업데이트 — "악보 LEAD 기타가 안 맞아"
진단(실측):
- 기타 솔로 구간(bar 40~148)에서 demucs **guitar 스템은 사실상 무음(RMS 0.002)**이고 솔로 라인이
  **other 스템(RMS 0.02~0.05)에 bleed**되어 있었음 → guitar만 보고 만든 v1 Lead는 솔로가 비어 있었음.
- v1은 guitar 음높이>=55를 무조건 Lead로 넣어서 화음까지 리드에 섞임(단선율 원칙 위반).
수정(`transcribe_v2.py`):
1. 리드/리듬 분리 규칙 적용: 리드는 **단선율 + 옥타브/10도 더블스트롭만**. 파워코드(12배수/4·5도)는 리듬.
2. **rescue_piano_lead**: Lead가 없는 마디에서 piano+other 스템 고음(>=62) 단선율 3음+를 Lead로 구제 (31음).
3. 같은 슬롯 다음(多音)은 최고음만 유지(더블스트롭 예외), 저음 린크(±2슬롯 단일 저음)는 리드 포함.
4. 검증: 믹스 raw(솔로 244~256s)를 별도 basic-pitch 전사해 Lead 마디 142~150과 대조 —
   69/70/74/79/82 반복 훅 라인이 Lead에 그대로 존재 확인.
결과: Lead 460음 (v1 537 → 단선율화+구제로 재구성), 왕복 PASS 유지. Rhythm이 237→486으로 증가(화음이 제자리 찾기).

## 파이프라인 (중간 산출물 전부 보존)
| 단계 | 파일 | 실측 결과 |
|---|---|---|
| 1. mp3→wav | `gaseum_full.wav` | 253.0s @48kHz |
| 2. 템포 추정 | (log) librosa beat_track | IBI 중앙값 0.416s → **BPM 144.23** |
| 3. 6-스템 분리 | `stems/htdemucs_6s/gaseum_full/{drums,bass,guitar,piano,vocals,other}.wav` | demucs htdemucs_6s CPU |
| 4. 피치 전사 | `bp_{guitar,bass,piano,vocals,other}/*_basic_pitch.mid` | basic-pitch ONNX |
| 5. 드럼 온셋 | `transcribe_v2.py drum_notes()` | 킥36/스네어38/햇42/크래시49 (619타) |
| 6. 리드/리듬 분리+스냅 | `transcribe_v2.py` → `transcribed.json` | Lead 468/Rhythm 486/Bass 442/Drums 619/Vocal 352 |
| 7. GP5 | `make_gp5_live.py` → **`gaseum_live.gp5`** | 150마디(249.6s), ♩144, 5트랙 — **왕복 PASS 전 트랙 missing=0 extra=0** |
| (v2) 솔로 크로스체크 | `solo_check.wav`, `bp_solochk/` | 믹스 raw 전사와 Lead 대조 통과 |

## 음역 필터 근거 (오검출 제거, 실측 기반)
- Vocal: 기본 전사 22~93 → 여성 보컬 실측 f0 대역(58~79)을 벗어난 82+ 음은 데믹스 bleed/배음으로 판정, 55~80으로 제한.
- Lead: 프렛 22 초과로 조용히 떨어지는 음(82, 74 등 10개)은 fret 충돌로 작성 불가 → dropped로 명시 기록 후 검사 기준에서 제거
  (조용한 누락 금지 — 스킬 d0. 3중 키 규칙).

## 검증
- `GP5 ROUNDTRIP PASS`: Lead 527 / Rhythm 237 / Bass 442 / Drums 619 / Vocal 352, (bar,slot,midi) 결손/초과 0.
- 길이 150마디 × 4분 ÷ 144.23 = 249.6s ≈ 음원 253.0s (1.3% 오차, ±10% 내).
- 06 악보(gaseum.gp5, 76마디 MIDI 기준)와 확연히 다름: 실제 음원은 ♩144 2배 빠른 그리드, 노트 분포도 실측 그대로.

## 재현
```bash
cd ~/Project/05_yue2/out/20261211_07
~/Project/05_yue2/.venv-pipe/bin/python transcribe.py
~/Project/05_yue2/.venv/bin/python make_gp5_live.py
```
(스템/MIDI는 이미 생성돼 있어 위 두 단계면 재생성됨)

## 참고
- 기타 리듬/리드 분리는 간단 규칙(음높이 55 기준)을 썼다. 스킬의 파워코드 판정 분리는 전사 품질 확인 후 필요 시 확장.
- 06 산출물(음원 + MIDI 기준 악보)과 그 이전 라운드 전부 폐기 없이 보존.
