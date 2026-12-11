#!/usr/bin/env python3
# 「사랑을 위하여」 하드 메탈 발라드 인스트루멘털 — Guitar Pro 5
# 편성: Piano / Rhythm Gtr / Lead Gtr / Bass / Drums  (보컬 없음)
# - 기타: 개방현 금지, 5~12프렛 음역만. 표준 E A D G B E 튜닝.
# - 코드 진행: Dm - Bb - F - C (하드 메탈 발라드 루프), 템포 82, 96마디 = 약 4분 41초
# - Drums: GP5 표준 MIDI 노트(36킥/38스네어/42하이햇/46오픈햇/49크래시)
# PyGuitarPro GP5 Pitfalls:
#   1) 한 비트에 같은 현번호 노트 2개 → write/read 비대칭으로 파일 손상. 드럼은 피스별 현 분리.
#   2) voice1 빈 비트 2개 이상 → 병합. 빈 비트는 1개만.
import guitarpro as gp, os, datetime

BPM = 82
QT = gp.Duration.quarterTime        # 960 tick
NBARS = 96                          # 96마디 * 4박 / 82bpm = 281s = 4분 41초
STD_TUNING_HIGH_TO_LOW = [64, 59, 55, 50, 45, 40]   # E4 B3 G3 D3 A2 E2
OPEN = [40, 45, 50, 55, 59, 64]                      # low->high (6번~1번)

CHORD = {
    "Dm": {"tones": [50, 53, 57, 62, 65, 69]},
    "Bb": {"tones": [46, 50, 53, 58, 62, 65]},
    "F":  {"tones": [41, 45, 48, 53, 57, 60, 65, 69]},
    "C":  {"tones": [48, 52, 55, 60, 64, 67]},
}
FORM = (["Dm","Bb","F","C"]*4 +
        ["Dm","Bb","F","C","Dm","Bb","F","C","F","C","Dm","Bb","F","C","Dm","Dm"] +
        ["Dm","Bb","F","C"]*4 +
        ["Dm","Bb","F","C","Dm","Bb","F","C","F","C","Dm","Bb","F","C","Dm","Dm"] +
        ["Dm","Bb","F","C","Dm","Bb","F","C","Dm","Bb","F","C","Dm","Bb","F","Dm"] +
        ["Bb","C","Dm","Bb","F","C","Dm","Dm"] +
        ["F","C","Dm","Dm","Bb","C","Dm","Dm"] +
        ["Dm","Bb","F","C","Dm","Bb","F","Dm"])

# ---- 표준 튜닝: (midi, 현) -> 프렛 검증용 ----
STR_OPEN = {6: 40, 5: 45, 4: 50, 3: 55, 2: 59, 1: 64}

def str_fret(midi, lo=5, hi=12):
    """midi 음을 [lo,hi] 프렛 범위에서 잡는 (현,프렛). 없으면 None. (개방현=0 자동 배제)"""
    best = None
    for sn, op in STR_OPEN.items():
        fr = midi - op
        if lo <= fr <= hi:
            cand = (sn, fr)
            if best is None or cand[1] < best[1]:
                best = cand
    return best

def mk_beat(voice, start, durv, notes, empty=False, octave=None):
    b = gp.Beat(voice, notes=[], duration=gp.Duration(durv, False), effect=gp.BeatEffect())
    b.start = start
    if octave is not None: b.octave = octave
    b.status = gp.BeatStatus.empty if empty else gp.BeatStatus.normal
    if not empty:
        for midi, sn in notes:
            b.notes.append(gp.Note(beat=b, value=midi, velocity=gp.Velocities.default,
                                   string=sn, type=gp.NoteType.normal))
    return b

def empty_one(v1, base):
    v1.beats = [mk_beat(v1, base, 1, [], empty=True)]

def verified(midi, sn, lo=5, hi=12, tag=""):
    fr = midi - STR_OPEN[sn]
    assert lo <= fr <= hi, f"fr fret out of range {tag} sn{sn} midi{midi} fr{fr}"
    return (midi, sn)

song = gp.Song(title="For the Sake of Love (Hard Metal Ballad / Instrumental)",
               artist="Kim Jong-hwan", album="YuE2 / arr. Hermes",
               words="Kim Jong-hwan", music="Kim Jong-hwan", tab="Hermes",
               tempoName="Ballad", tempo=BPM)
song.measureHeaders = [
    gp.MeasureHeader(number=i + 1, start=(i + 1) * QT,
                     timeSignature=gp.TimeSignature(4, gp.Duration(4, False), [2, 2, 2, 2]))
    for i in range(NBARS)]

def mk_track(no, name, inst, bank, ch):
    tr = gp.Track(song, number=no, name=name, fretCount=24, offset=0)
    tr.strings = [gp.GuitarString(i + 1, STD_TUNING_HIGH_TO_LOW[i]) for i in range(6)]
    tr.channel = gp.MidiChannel(channel=ch, effectChannel=1, instrument=inst,
                                volume=104, balance=64, chorus=2, reverb=4,
                                phaser=0, tremolo=0, bank=bank)
    tr.measures = []
    return tr

song.tracks = [
    mk_track(1, "Piano", 0, 0, 0),
    mk_track(2, "Rhythm Guitar", 29, 121, 1),
    mk_track(3, "Lead Guitar (5-12 fret)", 30, 121, 2),
    mk_track(4, "Bass", 33, 121, 3),
]
dr = mk_track(5, "Drums", 0, 120, 8)
dr.strings = [gp.GuitarString(i + 1, 0) for i in range(6)]
song.tracks.append(dr)

def fill_voice(track_idx, notes_fn):
    for i in range(NBARS):
        tr = song.tracks[track_idx]
        m = gp.Measure(tr, song.measureHeaders[i])
        v0, v1 = gp.Voice(m), gp.Voice(m); m.voices = [v0, v1]
        base = (i + 1) * QT
        v0.beats = notes_fn(i, v0, base)
        empty_one(v1, base)
        tr.measures.append(m)

# ---------- Piano: 8분 아르페지오 (5~12프렛, 표준 기타 음역으로 표기) ----------
def piano(i, v0, base):
    tones = CHORD[FORM[i]]["tones"]
    def put(midi):
        m = midi if 50 <= midi <= 76 else midi + 12
        snf = str_fret(m, lo=5, hi=12)
        assert snf, f"piano no pos for {midi}"
        return (m, snf[0])
    beats = [mk_beat(v0, base, 8, [put(tones[0]), put(tones[2]), put(tones[4])])]
    seq = [tones[2], tones[4], tones[min(5, len(tones) - 1)], tones[min(3, len(tones) - 1)],
           tones[2], tones[4], tones[1], tones[min(5, len(tones) - 1)]]
    for k in range(1, 8):
        beats.append(mk_beat(v0, base + k * 120, 8, [put(seq[(k - 1) % 8])]))
    return beats

# ---------- Rhythm: 16분 파워코드 (모든 음 5~12프렛, 개방현 없음) ----------
def power_chord(code):
    """루트+5도+옥타브 파워코드를 5~12프렛, 서로 다른 3개 현에서 찾는다."""
    root = {"Dm": 50, "Bb": 46, "F": 41, "C": 48}[code]
    while root < 48: root += 12
    for cand in range(root, root + 13):
        r  = str_fret(cand, 5, 12)
        f  = str_fret(cand + 7, 5, 12)
        r2 = str_fret(cand + 12, 5, 12)
        if r and f and r2 and len({r[0], f[0], r2[0]}) == 3:
            return [(cand, r[0]), (cand + 7, f[0]), (cand + 12, r2[0])]
    raise AssertionError(code)
POWER = {c: power_chord(c) for c in ("Dm", "Bb", "F", "C")}
for c, ns in POWER.items():
    for midi, sn in ns:
        verified(midi, sn, 5, 12, tag=c)

def rhythm(i, v0, base):
    notes = POWER[FORM[i]]
    return [mk_beat(v0, base + k * 60, 16, notes) for k in range(8)]

# ---------- Lead: 질문형/응답형 8마디 카운터 멜로디 (5~12프렛) ----------
LEAD_Q = {
    0:[45,48,50,52,None,50,48,None],
    1:[48,52,55,53,52,50,48,45],
    2:[45,48,50,53,None,53,52,50],
    3:[50,52,53,55,53,52,50,48],
    4:[57,55,53,52,None,50,48,45],
    5:[53,55,57,60,57,55,53,50],
    6:[55,57,60,62,60,57,55,53],
    7:[62,60,57,55,53,52,50,48],
}
def lead(i, v0, base):
    seq = LEAD_Q[i % 8]
    beats = []
    for k in range(8):
        midi = seq[k]
        if midi is None:
            beats.append(mk_beat(v0, base + k * 120, 8, []))
            continue
        snf = str_fret(midi, lo=5, hi=12) or str_fret(midi + 12, lo=5, hi=12)
        assert snf, f"lead no pos {midi}"
        m = STR_OPEN[snf[0]] + snf[1]
        b = mk_beat(v0, base + k * 120, 8, [(m, snf[0])])
        if k == 7 and seq[7] is not None:      # 프레이즈 끝 벤드
            b.notes[0].effect.bend = gp.BendEffect(
                type=gp.BendType.bend, value=2,
                points=[gp.BendPoint(0, 0), gp.BendPoint(6, 2), gp.BendPoint(12, 2)])
            b.notes[0].duration = gp.Duration(4, False)
        beats.append(b)
    return beats

# ---------- Bass: octave-8 TAB, 실음 8분 루트 워킹 ----------
def bass(i, v0, base):
    root = {"Dm": 38, "Bb": 34, "F": 29, "C": 36}[FORM[i]]  # 실음 (베이스 음역)
    pat = [root, root + 7, root + 12, root + 7, root, root + 12, root + 7, root + 10]
    beats = []
    for k in range(8):
        m = pat[k]
        while m < 45: m += 12
        snf = str_fret(m, lo=2, hi=15)
        assert snf, f"bass no pos {m}"
        beats.append(mk_beat(v0, base + k * 120, 8, [(m, snf[0])], octave=gp.Octave.ottavaBassa))
    return beats

# ---------- Drums ----------
# 같은 비트 내 동일 현번호 금지 → 피스별 현 매핑: 6=킥 5=스네어 4=하이햇 3=크래시 2=오픈햇 1=라이드
KICK, SNARE, HAT, OPENHAT, CRASH, RIDE = 36, 38, 42, 46, 49, 51
KIT = {KICK: 6, SNARE: 5, HAT: 4, CRASH: 3, OPENHAT: 2, RIDE: 1}
def drum_beat(voice, start, durv, hits):
    b = gp.Beat(voice, notes=[], duration=gp.Duration(durv, False), effect=gp.BeatEffect())
    b.start = start
    b.status = gp.BeatStatus.normal
    for midi in hits:
        b.notes.append(gp.Note(beat=b, value=midi, velocity=gp.Velocities.default,
                               string=KIT.get(midi, 4), type=gp.NoteType.normal))
    return b

def fill_drums():
    for i in range(NBARS):
        tr = song.tracks[4]
        m = gp.Measure(tr, song.measureHeaders[i])
        v0, v1 = gp.Voice(m), gp.Voice(m); m.voices = [v0, v1]
        base = (i + 1) * QT
        blk = i % 8
        first = [KICK, HAT, CRASH] if blk == 0 else [KICK, HAT]
        if blk % 3 == 0:   beat5, beat7 = [KICK, HAT], [SNARE, HAT]
        elif blk % 3 == 1: beat5, beat7 = [HAT], [SNARE, HAT]
        else:              beat5, beat7 = [KICK, HAT], [SNARE, OPENHAT]
        oh = [OPENHAT] if blk % 2 == 1 else [HAT]
        pat8 = [first, oh, [SNARE, HAT], oh, beat5, oh, beat7, [KICK, HAT]]
        for k in range(8):
            v0.beats.append(drum_beat(v0, base + k * 120, 8, pat8[k]))
        empty_one(v1, base)
        tr.measures.append(m)

fill_voice(0, piano)
fill_voice(1, rhythm)
fill_voice(2, lead)
fill_voice(3, bass)
fill_drums()

stamp = datetime.datetime.now().strftime("%Y%m%d")
outdir = f"out/{stamp}"
os.makedirs(outdir, exist_ok=True)
out = f"{outdir}/sarangeul_metalballad_instr.gp5"
gp.write(song, out)
print("WROTE", out, os.path.getsize(out), "bytes")
print("POWER:", {k: [(m, sn, m - STR_OPEN[sn]) for m, sn in v] for k, v in POWER.items()})
print("마디:", NBARS, "예상길이:", round(NBARS * 4 * 60 / BPM, 1), "초 = 약", round(NBARS * 4 / BPM), "분")
