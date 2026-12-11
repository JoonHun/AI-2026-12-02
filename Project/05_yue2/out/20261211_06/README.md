# 가슴만 알죠 — 리얼 사운드 + GP5 (06 라운드)

날짜: 2026-12-11 (KST) · 원곡: 「가슴만 알죠」(소향, 사의찬미 OST, 2018) 정서 기반 오리지널 메탈 발라드

## 05 라운드 반려 원인 (실측 진단)
1. **"미디 음악 같다"** — 05 DiffRhythm `vocal_mix.wav`를 스펙트럼으로 실측한 결과
   플랫니스 0.008(= broadband 노이즈). 여성 보컬 대역(200–1000Hz)이 노래가 아니라 노이즈로 채워져 있었음.
   게다가 DiffRhythm base(max_frames=2048)는 `get_lrc_token`에서 `end_frame = max_frames if max_frames == 2048`
   때문에 250초 요청을 **조용히 95.1초로 잘라서** 생성 (요구 4:00~5:00 위반).
2. **"악보 엉망"** — 두 원인:
   a) GP5 비트를 240틱(=1슬롯)으로 썼는데 `gp.Duration.fromTime(240)`이 8분으로丸め돼
      파일 안에서 슬롯이 2배 미끄러짐 (실측: Drums 1076개 어긋남).
      → 16분 단일 길도(SLOT_T=120틱, `fromTime(120)→16분` 왕복 확인)로 재작성 → **왕복 PASS**.
   b) DiffRhythm은 즉흥 생성이라 04 MIDI와 구조 자체가 다른 곡 → 악보-음원 불일치의 근본 원인.

## 이번 라운드 결과
| 파일 | 내용 | 검증 |
|---|---|---|
| `gaseum_acestep.mp3` | **ACE-Step 1.5 리얼 사운드 풀곡** (여성 보컬이 실제 가사 발성) | 4:13.0 = 253.0초, 48kHz stereo mp3. 20/60/120/200초 구간 YIN 유성음 89~100%, f0 94~235Hz, 플랫니스 0.0001 (05의 0.008 대비 톤성 100배) |
| `gaseum.gp5` | Lead/Rhythm/Bass/Drums/Vocal 5트랙 GP5 (♩72, Gm, 76마디) | 왕복 (bar,slot,midi) 3중 키: 전 트랙 missing=0 extra=0 — `GP5 ROUNDTRIP PASS` |
| `gaseum_src.mid` | 악보 기준 MIDI (04 결정적 작곡기 산출물 사본) | pretty_midi 왕복 5트랙 음 수 일치 |
| `gaseum_lyrics.txt` | ACE-Choice 가사 (「가슴만 알죠」 정서 기반 신규 작사, Intro/Verse/Pre/Chorus/Solo/Bridge/Outro) | — |
| `gaseum.toml` | ACE-Step 생성 config | — |
| `gen_acestep.sh` | 재생성 명령 | 생성 로그: Total 59.3s (LM 46.7 + DiT 12.6) |
| `gen_acestep.log` | 전체 생성 로그 | `Generation successful` |
| `diff_stems/htdemucs/vocal_mix/` | (참고) 05 음원을 demucs로 분리한 vocals/no_vocals | 구버전 진단용 보존 |
| `output/*.mp3` | ACE-Step 원본 출력 (seed 1215903653) | — |

## ACE-Step 실행법 (재현)
```bash
cd ~/Project/05_yue2/acestep_repo
bash ../out/20261211_06/gen_acestep.sh   # = cli.py --config gaseum.toml --backend pt
```
- GB10(aarch64) 전용 포크 `marcusau2/ACE-Step-1.5-dgx-spark` 사용 (torchcodec 없이 soundfile+ffmpeg 저장).
- 모델: HF `ACE-Step/Ace-Step1.5` → `~/Project/05_yue2/hf`에 다운로드(9.4GB) 후
  `checkpoints/`에 `acestep-v15-turbo` 등 symlink.
- `thinking=True` + `--config`에서 `instruction.txt`(LM 프롬프트)가 있으면 대화형 편집을 건너뜀.
  첫 실행은 해당 파일이 없어 EOF로 죽고, 두 번째 실행부터 통과.
- seed는 `gaseum.toml`에서 고정하지만 런타임이 실제 seed를 찍어냄(로그의 Seed 값 확인).

## 주의
- 악보(gaseum.gp5)는 04 결정적 MIDI 기준, 음원(gaseum_acestep.mp3)은 ACE-Step 생성이라
  둘은 같은 곡 컨셉(♀ 보컬 메탈 발라드 · ♩72 · Gm · 동일 가사 구조)이지만 노트 단위로 1:1은 아님.
  노트 단위 1:1이 필요하면 MIDI를 사운드폰트가 아닌 실연주 엔진으로 렌더하는 별도 라운드가 필요.
- 05(95초 DiffRhythm wav 6종), 04(MIDI/MusicXML), 03(Stormbringer) 모두 폐기 없이 보존.
