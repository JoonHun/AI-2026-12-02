# 'Stormbringer' — G단조 빠른 헤비메탈 연주곡

작성일: 2026-12-11 | 작곡: Hermes 결정적 작곡기 (시드 7731)

## 곡 정보
- 템포: ♩=150, 4/4, 44마디 사용 ≈ 1:13
- 키: G단조 (Gm 펜타토닉: G Bb C D F)
- 코드: Gm – Eb – F – D – Cm – Bb
- 구조: Intro(4) / Riff-A(8) / Riff-A'(8) / Break(4) / Riff-B(8) / Solo 8마디(4마디 릭×2세트) / Outro(4)

## '탁함' 방지 설계 (이번 곡 적용 원칙)
1. 리듬 기타 = 파워코드(루트+5도)만. 3도·7도·9도 음정 금지 — 사운드폰트 저음역 불협 뭉개짐 원인
2. 리드 = 단선율만 (화음 겹침 없음), 솔로 상한 86 = 1현 22프렛
3. 킥-베이스 동일 슬롯 정렬(로킹)
4. 키/코러스 패드 트랙 제거 (음역 점유·리버브 뭉개짐 제거)

## 파일
| 파일 | 내용 |
|---|---|
| `compose_stormbringer.py` | 작곡기 (시드 인자로 변주: `python compose_stormbringer.py out.mid <seed>`) |
| `stormbringer_src.mid` | 원곡 MIDI (Lead/Rhythm/Bass/Drums, 4트랙) |
| `stormbringer.mp3` | MuseScore 사운드폰트 렌더 (192kbps) |
| `stormbringer.pdf` | 총보 PDF (5쪽) |
| `stormbringer_official.musicxml` | 악보 소스 (music21 검증: 불량 마디 0) |
| `stormbringer_official.gp5` | 기타프로그 (슬롯 수준 왕복 PASS) |

## 재생성 명령
```
source ~/Project/05_yue2/.venv/bin/activate
cd ~/Project/05_yue2/out/20261211_02
python compose_stormbringer.py stormbringer_src.mid 7731
python ../../pipe/midi_to_score.py stormbringer_src.mid --bpm 150 --title "Stormbringer" --out stormbringer_official --no-merge
DISPLAY=:99 QT_QPA_PLATFORM=xcb ~/Project/05_yue2/tools/squashfs-root/AppRun stormbringer_src.mid -o stormbringer.mp3 -b 192
DISPLAY=:99 QT_QPA_PLATFORM=xcb ~/Project/05_yue2/tools/squashfs-root/AppRun stormbringer_src.mid -o stormbringer.pdf
```

## 검증 (2026-12-11 완료)
- Lead ≤86 PASS (86) / Bass ≥28 PASS (29)
- gp5 슬롯 수준 왕복: Lead 72/72, Rhythm 311/311, Bass 338/338, Drums 647/647 — missing 0 PASS
  (노트 수 차이는 동시 슬롯 화음의 (마디,슬롯,피치) 집합 합치기 때문, 결손 아님)
- musicxml: music21 재파싱 전 마디 QL=4.0 PASS (불량 0개)
- mp3 73.5초 / PDF 5쪽

## 파이프 수정 이력 (`pipe/midi_to_score.py`, 이번 곡 작업 중 수정)
1. `snap()` 스케일 버그: `k = 4*target/(div*grid)` → BPM이 상쇄되어 자기 곡(div=480)에서
   슬롯이 4배 과축소(48마디→12마디). `k = 4.0/div`로 수정 (틱→16분 슬롯은 BPM 무관).
2. gp5 마디 헤더/비트 배치: `start=(i+1)*QT(960)` → `(i+1)*3840`, `base=(mi+1)*QT` → `mi*3840`
   (4/4 마디 = 16슬롯×240틱).
3. musicxml 화음 클리핑: 그룹 최대치(최대 16슬롯) 클리핑이 마디 경계를 넘어 QL>4 불량 마디를
   만들던 것 → 다음 온셋까지로 자르도록 수정.
