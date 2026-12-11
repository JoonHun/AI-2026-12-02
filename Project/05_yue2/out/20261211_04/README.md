# 가슴만 알죠 — 메탈 발라드 (소향, 사의찬미 OST 오마주)

작성일: 2026-12-11 | 세그: Intro|V1|Pre|Chorus|V2|Pre|Chorus|Solo|Chorus×2|Outro (76마디)
템포 ♩=72 (4/4) | 키 Gm (화성단조) | 길이 4:13 (253.3s) — 요구 4:00~5:00 충족(계산: 76×4×60/72)

## 최종 산출물
| 파일 | 내용 |
|---|---|
| `gaseum_metal.mp3` | 4악기(일렉리드/일렉리듬/베이스/드럼)+보컬 가이드 렌더 (MuseScore MS Basic, 192k, 256.4s) |
| `gaseum_score.pdf` | 일렉리드/일렉리듬/보컬 3파트 악보 (10페이지, MusicXML 렌더) |
| `gaseum_vocal_lead_rhythm.musicxml` | 위 악보의 편집 가능 소스 (Lead/Rhythm/Vocal) |
| `src.mid` | 5트랙 SMF (Lead/Rhythm/Bass/Drums/Vocal) — 왕복 검증 통과 |

## 중간 산출물 (삭제하지 않음)
| 파일 | 용도 |
|---|---|
| `compose_gaseum.py` | 결정적 작곡기 (시드 20181127 = 원곡 발표일, 재현 가능) |
| `write_smf.py` | 작곡기 출력 → SMF 직접 기록 (pretty_midi write 회피) |
| `make_vocal_score.py` | SMF → MusicXML 직접 생성기 (music21 8GB 폭주 대체품) |
| `gaseum_metal.mid` | 작곡기 1차 출력 (pretty_midi write 경로) |
| `rest_test.*` | 쉼표 글리프 진단용 최소 재현 파일 |
| `score_p1.png`, `gen.log`, `render*.log` | 렌더 검증/로그 |

## 가사 (Bugs/Genius 2곳 교차 확인)
제목은 원제가 **「가슴만 알죠」**(소향, 2018-11-27, 사의찬미 OST Part.1, 작사/곡 홍진영) — 요청의 "가슴을 알죠"는 이 곡으로 판단.
V1 8행 / Pre-Cho 4행 / Chorus 4행 / V2 4행 / Bridge 2행을 음절 수 그대로 보컬 멜로디에 사용.
원곡 BPM 실측값은 확인 불가해 메탈 발라드 관례(♩=66~84)에서 72 채택.

## 이 라운드에 고친 것 (재현 기록)
1. `sec_iter()` bar 증가 위치: 세그 시작에만 +=n → 마디마다 +=1 (BARINFO 1마디 빼고 전부 누락되던 원인)
2. `notes_of()` 초/슬롯 혼동: pretty_midi start는 초 단위인데 슬롯으로 착각 → tick 환원식 고정
3. SMF 직접 기록(`write_smf.py`): pretty_midi write가 만드는 corrupt(38M tick) 파일 회피. 채널 분리(드럼 ch9) 필수
4. music21 Score 경로 76마디×5파트에서 8GB 폭주 → ElementTree 직접 MusicXML 생성기로 교체
5. MusicXML 마디 무결정 3종: (a) 화음은 `<chord/>` 묶음(피치마다 duration 세면 합 폭증),
   (b) 틱표 slot×30(SLOTDUR), (c) 마디당 non-chord duration 합 == 480 검증 게이트
6. 쉼표 `<type>` 요소는 넣지 않는다 (MuseScore가 'z'처럼 보이는 16분 쉼표 글리프와 혼동 유발)

## 알려진 한계
- 신스 사운드폰트(MS Basic) 렌더라 실연주 톤은 아님 (DiffRhythm 실오디오 버전은 03 폴더에 별도로 있음)
- MusicXML은 16분 그리드 표기(지속음 병합 없음) — 악보 편집기에서 점음표로 다듬어 쓸 것
