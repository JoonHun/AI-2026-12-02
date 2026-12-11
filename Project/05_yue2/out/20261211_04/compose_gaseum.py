# -*- coding: utf-8 -*-
"""가슴만 알죠(소향, 사의찬미 OST) 메탈 발라드 작곡기.

- 원곡(장르=발라드/OST, 4/4) 구조 축: Intro | V1 | Pre | Chorus | V2 | Pre | Chorus | Bridge/Solo | Chorus+ | Outro
- 가사 음절 수( Bugs/Genius 교차 확인본) 기반 결정적 보컬 멜로디 생성
- 악기: Lead(Guitar) / Rhythm(Guitar) / Bass / Drums / Vocal(악보용 가이드)
- 키: G minor (사용자 선호), BPM 76 (4/4)
- 64마디 * 4박 * 60/76 = 202초 = 3분22초... 확인 필요 -> 76마디로 조정
"""
import json
import os
import random
from fractions import Fraction

import pretty_midi as pm

HERE = os.path.dirname(os.path.abspath(__file__))
BPM = 72
DIV = 480          # ticks per quarter
SLOT = DIV // 4    # 16th grid
SEED = 20181127    # 원곡 발표일

# ---------------------------------------------------------------- 가사 (Bugs/Genius 교차 확인)
LYRICS = {
    "V1": ["그대 그리움에 또 하루가", "그대 보고 싶어 눈 감아요",
           "자꾸만 내 곁을 멀어지는 그대 모습", "안돼요 안돼요 안돼",
           "우리 사랑하면 안되겠죠", "정말 사랑은 이기적이죠",
           "그대 바라보는 하루가 또 힘드네요", "가슴이 가슴이 아파"],
    "PC": ["사랑한 만큼 아픈가 봐요", "사랑하면 안될 사람이라서",
           "눈이 멀어도 귀가 막힌 데도", "그대를 사랑할 수만 있다면"],
    "CH": ["가슴만 알죠 내 소중한 사람", "너만 바라보면 내 맘이 아파",
           "사랑한 만큼 아픈가 봐요", "사랑하면 안될 사람이라서"],
    "V2": ["그대 기다림에 또 하루가", "나는 그리움만 품고 살죠",
           "내겐 상처 따윈 아무래도 괜찮아요", "아프고 아프고 아파"],
    "BR": ["사랑한 만큼 아픈가 봐요", "사랑하면 안될 사랑이라서"],
}

def syl(line):
    """Hangul syllable blocks = 음절 수."""
    return sum(1 for ch in line if "\uac00" <= ch <= "\ud7a3")

# ---------------------------------------------------------------- 세그 표 (마디 번호 1-base)
# (이름, 마디수, 코드진행 4마디 루프)
I, b, VI, iv, v, VII = "Gm", "Bb", "Eb", "Cm", "Dm", "F"
PROG_A = [I, b, VI, iv]      # Gm Bb Eb Cm
PROG_B = [VI, b, I, v]       # Eb Bb Gm Dm
PROG_C = [iv, VII, b, I]     # Dm F Bb Gm
PROG_D = [I, VI, b, v]       # Gm Eb Bb Dm
SECTIONS = [
    ("Intro",  4, PROG_A),
    ("V1",     8, PROG_A),
    ("Pre",    4, PROG_B),
    ("Chorus", 8, PROG_C + PROG_D),
    ("V2",     8, PROG_A),
    ("Pre",    4, PROG_B),
    ("Chorus", 8, PROG_C + PROG_D),
    ("Solo",   8, PROG_A),          # 브릿지+솔로
    ("Solo2",  4, PROG_B),          # 솔로 후반 빌드업 (4마디)
    ("Chorus", 8, PROG_C + PROG_D),
    ("Chorus", 8, PROG_C + PROG_D),  # 3회차 후렴 (메탈 발라드 클라이맥스)
    ("Outro",  4, PROG_A),
]
NBAR = sum(n for _, n, _ in SECTIONS)   # 계산 검증
assert 240 <= NBAR * 4 * 60.0 / BPM < 300, (NBAR, NBAR * 4 * 60.0 / BPM)

CHORD_ROOT = {"Gm": 55, "Bb": 46, "Eb": 51, "Cm": 48, "Dm": 50, "F": 53, "Cm7": 48}
CHORD_TONES = {"Gm": [55, 58, 62], "Bb": [46, 50, 53], "Eb": [51, 55, 58],
               "Cm": [48, 51, 55], "Dm": [50, 53, 57], "F": [53, 57, 60], "Cm7": [48, 51, 55, 58]}
GUITAR_OPEN = [40, 45, 50, 55, 59, 64]  # E A D G B E (low->high)

# 보컬 레인지 (MIDI)
V_LO, V_HI = 58, 79   # Bb3..G5

rnd = random.Random(SEED)

def sec_iter():
    bar = 1
    for name, n, prog in SECTIONS:
        for k in range(n):
            yield bar, name, prog[k % len(prog)], k, n
            bar += 1

BARINFO = {}
for _row in sec_iter():
    _bar, _name, _chord, _k, _n = _row
    BARINFO[_bar] = (_name, _chord, _k, _n)
assert set(BARINFO) == set(range(1, NBAR + 1)), sorted(set(range(1, NBAR+1)) - set(BARINFO))

# ---------------------------------------------------------------- 드럼 패턴
KICK_BAL = [0, 8]                    # 발라드 킥
KICK_POW = [0, 7, 8, 10]             # 후렴 킥
SNR = [4, 12]
RIDE = [0, 4, 8, 12]
HAT8 = [2, 6, 10, 14]

def drums_track():
    t = pm.Instrument(program=0, name="Drums")
    def hit(bar, slot, note, vel=95, dur=1):
        tb = (bar - 1) * 16 * SLOT
        t.notes.append(pm.Note(vel, note, tb + slot * SLOT, tb + (slot + dur) * SLOT))
    for bar in range(1, NBAR + 1):
        name, chord, k, n = BARINFO[bar]
        heavy = name in ("Chorus", "Solo", "Solo2")
        last = (k == n - 1)
        kick = KICK_POW if heavy else KICK_BAL
        for s in kick:
            hit(bar, s, 36, 108 if heavy else 92)
        for s in SNR:
            hit(bar, s, 38, 98 if heavy else 82)
        ride = RIDE if not heavy else RIDE + HAT8
        for s in ride:
            hit(bar, s, 51, 62 if heavy else 48)   # ride/crash-ish
        if heavy or name == "Solo2":                                    # 8분 하이햇 추가
            for s in range(0, 16, 2):
                hit(bar, s, 42, 58)
        if last:                                     # 필
            for i, s in enumerate([8, 10, 12, 14]):
                hit(bar, s, 38 if i % 2 else 49, 92)
        if bar == 1 or (name == "Chorus" and k == 0):
            hit(bar, 0, 49, 100, dur=4)              # crash
    return t

# ---------------------------------------------------------------- 리듬 기타 (파워코드 root+5th)
POWER_ROOT = {"Gm": 43, "Bb": 46, "Eb": 51, "Cm": 48, "Dm": 50, "F": 53}  # 저음현 루트

def rhythm_track():
    t = pm.Instrument(program=26, name="Rhythm")  # jazz electric guitar
    def put(bar, slot, midi, vel, dur=1):
        tb = (bar - 1) * 16 * SLOT
        t.notes.append(pm.Note(vel, midi, tb + slot * SLOT, tb + (slot + dur) * SLOT))
    for bar in range(1, NBAR + 1):
        name, chord, k, n = BARINFO[bar]
        root = POWER_ROOT.get(chord, CHORD_ROOT[chord] - 12)
        if name == "Intro":
            if k < 2:
                continue                              # 인트로 2마디 침묵(리드 아르페지오 전용)
            for s in (0, 8):                          # 장기 코드 톤
                put(bar, s, root, 62, dur=8)
                put(bar, s, root + 7, 56, dur=8)
            continue
        if name == "Outro":
            if k <= 2:
                for s in (0,):
                    put(bar, s, root, 60, dur=12)
                    put(bar, s, root + 7, 54, dur=12)
            continue
        if name == "V1" or (name == "V2" and k < 4):   # 절 전반: 오프비트 업스트로크
            for s in (4, 12):
                put(bar, s, root, 66, dur=2)
                put(bar, s, root + 7, 60, dur=2)
            if name == "V2":
                for s in (0, 8):
                    put(bar, s, root, 70, dur=2)
                    put(bar, s, root + 7, 64, dur=2)
            continue
        if name == "V2":                               # 절 후반: 4분 스트럼
            for s in (0, 4, 8, 12):
                put(bar, s, root, 76, dur=2)
                put(bar, s, root + 7, 70, dur=2)
            continue
        if name == "Pre":                              # 갈롭 빌드업
            for s in (0, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15):
                put(bar, s, root, 80, dur=1)
                put(bar, s, root + 7, 74, dur=1)
            continue
        # Chorus / Solo: 갈롭 파워코드 (16분 갈롭: 0,2,3 / 4,6,7 ...)
        for s in range(0, 16, 4):
            put(bar, s, root, 104, dur=2)
            put(bar, s, root + 7, 96, dur=2)
            put(bar, s + 2, root, 88, dur=1)
            put(bar, s + 2, root + 7, 82, dur=1)
            put(bar, s + 3, root, 86, dur=1)
            put(bar, s + 3, root + 7, 80, dur=1)
    return t

# ---------------------------------------------------------------- 베이스 (루트 8분, 후렴 4분+5도 워킹)
def bass_track():
    t = pm.Instrument(program=34, name="Bass")
    def put(bar, slot, midi, vel, dur):
        tb = (bar - 1) * 16 * SLOT
        t.notes.append(pm.Note(vel, midi, tb + slot * SLOT, tb + (slot + dur) * SLOT))
    for bar in range(1, NBAR + 1):
        name, chord, k, n = BARINFO[bar]
        root = CHORD_ROOT[chord] - 12
        if root < 28:
            root += 12
        if name in ("Intro",) and k < 2:
            continue
        if name == "Outro":
            if k <= 2:
                put(bar, 0, root, 78, dur=12)
            continue
        if name in ("V1",) or (name == "V2" and k < 4):
            put(bar, 0, root, 82, dur=8)
            put(bar, 8, root, 76, dur=6)
            put(bar, 14, root + 7, 70, dur=2)
            continue
        if name in ("Chorus", "Solo", "Solo2", "Pre") or name == "V2":
            put(bar, 0, root, 100, dur=4)
            put(bar, 4, root, 96, dur=4)
            put(bar, 8, root + (7 if k % 2 else 0), 100, dur=4)
            put(bar, 12, root + 5, 92, dur=4)
            continue
    return t

# ---------------------------------------------------------------- 보컬 멜로디 (가사 음절 기반, 결정적 워크)
# 모티프: 8분 위주 워크, 절은 낮게, 후렴은 상향 점프 + 고음 유지
def motif_line(rng, start_pitch, n_syl, lo, hi, up=True):
    """n_syl 음절의 (pitch, slots) 리스트. 8분 그리드 워크."""
    out = []
    p = start_pitch
    scale = [0, 2, 3, 5, 7, 10]        # natural minor steps from root(G)=55
    def clamp(x):
        while x < lo: x += 12
        while x > hi: x -= 12
        return x
    for i in range(n_syl):
        last = (i == n_syl - 1)
        step = rng.choice([-2, -1, 1, 2]) if i else 0
        if up and i == 0:
            step = rng.choice([2, 4]) if n_syl <= 6 else rng.choice([0, 2])
        deg = None
        # 스케일 음으로만 이동
        base = 55
        cand = p + step
        near = min(scale, key=lambda s: abs((base + s % 12) - (base + (cand - base) % 12)))
        cand = clamp(p + step)
        # 코드톤 보정: 매 4음절마다 코드톤으로 수렴
        d = (cand - 55) % 12
        ok = [0, 3, 5, 7, 8, 10, 2]
        if d not in ok:
            cand = clamp(cand + (1 if d in (1, 11) else (2 if d == 6 else -1)))
        p = cand
        dur = 4 if last else (4 if rng.random() < 0.5 else 2)
        if last:
            dur = 6 if rng.random() < 0.35 else 4
        out.append((p, dur))
        if sum(d for _, d in out) >= 16:
            break
    # 총합이 16이 되도록 마지막 음 연장
    tot = sum(d for _, d in out)
    if tot < 16:
        p, d = out[-1]
        out[-1] = (p, d + (16 - tot))
    elif tot > 16:
        over = tot - 16
        p, d = out[-1]
        out[-1] = (p, max(2, d - over))
    return out

def vocal_track():
    t = pm.Instrument(program=53, name="Vocal")  # voice oohs (가이드 악보용)
    lines_by_sec = []
    # 세그별 가사 배치: (section, bar_idx_in_sec, line)
    plan = []
    bar = 1
    for name, n, prog in SECTIONS:
        if name in ("V1", "V2", "Pre", "Chorus", "Solo", "Outro", "Intro"):
            pass
        bar += n
    bar = 1
    def lines_for(name, k):
        if name == "Intro":
            return None
        if name == "V1":
            return LYRICS["V1"][k] if k < 8 else None
        if name == "Pre":
            return LYRICS["PC"][k] if k < 4 else None
        if name == "Chorus":
            seq = LYRICS["CH"] + LYRICS["CH"]
            return seq[k % 8]
        if name == "V2":
            return LYRICS["V2"][k] if k < 4 else (LYRICS["V2"][k - 4] if k < 8 else None)
        if name == "Solo":
            return LYRICS["BR"][k] if k < 2 else None      # 브릿지 2마디만 보컬
        if name == "Outro":
            return LYRICS["CH"][0] if k == 0 else None
        return None
    def put(bar, slot, midi, vel, dur):
        tb = (bar - 1) * 16 * SLOT
        t.notes.append(pm.Note(vel, midi, tb + slot * SLOT, tb + (slot + dur) * SLOT))
    rng = random.Random(SEED + 7)
    for bar in range(1, NBAR + 1):
        name, chord, k, n = BARINFO[bar]
        line = lines_for(name, k)
        if not line:
            continue
        ns = syl(line)
        ns = min(ns, 8)
        if name in ("V1", "V2"):
            notes = motif_line(rng, 60 + rng.choice([0, 2]), ns, 58, 69, up=False)
        elif name == "Pre":
            notes = motif_line(rng, 62 + rng.choice([0, 3]), ns, 58, 74, up=True)
        elif name == "Chorus":
            notes = motif_line(rng, 69 + rng.choice([0, 1, 3]), ns, 62, 79, up=True)
        elif name == "Solo":
            notes = motif_line(rng, 65, ns, 60, 76, up=True)
        elif name == "Outro":
            notes = motif_line(rng, 62, ns, 58, 72, up=False)
        else:
            continue
        vel = 100 if name == "Chorus" else 88
        s = 0
        for p, d in notes:
            put(bar, s, int(p), vel, d)
            s += d
            if s >= 16:
                break
    return t

# ---------------------------------------------------------------- 리드 기타 (아르페지오 인트로 + 후렴counter + 솔로)
def lead_track():
    t = pm.Instrument(program=27, name="Lead")
    def put(bar, slot, midi, vel, dur):
        assert (bar - 1) * 16 + slot + dur <= NBAR * 16, (bar, slot, dur)
        assert 28 <= midi <= 86, (bar, midi)
        tb = (bar - 1) * 16 * SLOT
        t.notes.append(pm.Note(vel, midi, tb + slot * SLOT, tb + (slot + dur) * SLOT))
    rng = random.Random(SEED + 13)
    # Intro 4마디: 클린 아르페지오
    arp_bars = 4
    for b in range(1, arp_bars + 1):
        name, chord, k, n = BARINFO[b]
        tones = [x + 12 for x in CHORD_TONES[chord]]
        for i, s in enumerate([0, 3, 6, 9, 12]):
            put(b, s, tones[i % len(tones)], 72, dur=3)
        put(b, 15, tones[-1], 64, dur=1)
    # Chorus: 보컬 숨(2,3,4마디 오프비트)에 카운터 멜로디
    # Solo 8마디: 4마디 세트 리프
    SOLO_SETS = []
    for si in range(2):
        base = rng.choice([67, 70, 72])
        pat = []
        p = base
        for i in range(16):
            p += rng.choice([-3, -2, -1, 1, 2, 3])
            p = max(64, min(86, p))
            d = rng.choice([1, 1, 2, 2, 3])
            pat.append((p, d))
        SOLO_SETS.append(pat)
    for bar in range(1, NBAR + 1):
        name, chord, k, n = BARINFO[bar]
        if name == "Solo":
            pat = SOLO_SETS[k % 2]
            s = 0
            tones = CHORD_TONES[chord]
            for p, d in pat:
                pp = int(p)
                dd = (p - 55) % 12
                if dd not in (0, 2, 3, 5, 7, 8, 10):
                    pp += 1 if dd in (1, 11) else -1
                pp = max(64, min(86, pp))
                put(bar, s, pp, 102, dur=d)
                s += d
                if s >= 14:
                    break
            # 마무리 롱ノート
            put(bar, max(s, 12), int(SOLO_SETS[k % 2][-1][0]), 96, dur=16 - max(s, 12))
        elif name == "Chorus":
            if k % 4 in (1, 3):    # 보컬 빈 박에 답
                tones = [x for x in CHORD_TONES[chord] if x >= 64] or [x + 12 for x in CHORD_TONES[chord]]
                put(bar, 10, int(tones[-1]), 88, dur=6)
        elif name == "Pre" and k >= 2:
            put(bar, 0, 67, 84, dur=16)   # 빌드업 지속음
            put(bar, 8, 70, 84, dur=8)
    return t

# ---------------------------------------------------------------- SMF 쓰기
def to_smf(tracks, path, tempo=BPM):
    s = pm.PrettyMIDI(initial_tempo=tempo)
    for t in tracks:
        if t.notes:
            s.instruments.append(t)
    s.write(path)
    return len(s.instruments)

def main():
    trs = [lead_track(), rhythm_track(), bass_track(), drums_track(), vocal_track()]
    n = to_smf(trs, os.path.join(HERE, "gaseum_metal.mid"))
    dur = NBAR * 4 * 60.0 / BPM
    print(f"saved src.mid instruments={n} bars={NBAR} bpm={BPM} dur={dur:.1f}s ({int(dur//60)}:{int(dur%60):02d})")
    assert 240 <= dur < 300, dur
    # 가사/음절 검증 출력
    for sec in ("V1", "PC", "CH", "V2", "BR"):
        print(sec, [syl(l) for l in LYRICS[sec]])
    # 노트 분포
    for t in trs:
        if not t.notes:
            continue
        ml = [x.pitch for x in t.notes]
        bars = sorted({int(x.start / (16 * SLOT)) for x in t.notes})
        print(f"{t.name:8s} notes={len(t.notes):4d} range={min(ml)}-{max(ml)} bars={len(bars)}")
    print("CHECK PASS")

if __name__ == "__main__":
    main()
