#!/usr/bin/env python3
# 「사랑을 위하여」 (orchestral 풀버전) Guitar Pro 5 — PyGuitarPro
# 전사 ABC(out/orchestral_transcribed.abc) 기반. MusicXML 과 동일 구성: Vocal + Rhythm + Lead.
# [PyGuitarPro GP5 파서 버그] 빈(=empty) 비트가 2개 이상이면 start가 같지 않아도 하나로 병합됨.
#  → 우회: 빈 voice1은 단일 빈 비트(whole) 1개, 빈 마디는 무음 normal 8분음표 x8로 채움.
#         lead/vocal 은 8비트 x start=k*120틱 절대값으로 병합 방지.
import guitarpro as gp, json, re, os

d = json.load(open("out/gp5_input.json"))
BPM = d["bpm"]; CODES = d["codes"]; LEAD = d["lead_bars"]; VBAR = d["vocal_bars"]; NBARS = d["nbars"]

OPEN = [40, 45, 50, 55, 59, 64]           # Drop D low->high (6번=D2)
TUNE_HIGH_TO_LOW = [64, 59, 55, 50, 45, 40]
ROOT_SEMI = {'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}
LET = dict(ROOT_SEMI)
QT = gp.Duration.quarterTime              # 960

def parse_root(code):
    r = re.match(r'([A-G][#b]?)', code.split('/')[0]).group(1)
    return (ROOT_SEMI[r[0]] + (1 if '#' in r else -1 if 'b' in r else 0)) % 12

def power_fret(code):
    return (parse_root(code) - 2) % 12

def abc_to_midi(acc, n, com):
    m = 60 + LET[n.upper()]
    if n.isupper(): m -= 12
    return m + acc.count('^') - acc.count('_') - com.count(',')

def str_fret(midi):
    for si, op in enumerate(OPEN):
        if 0 <= (midi - op) <= 14:
            return (6 - si, midi - op)
    return (6, midi - OPEN[0])

def mk_beat(voice, start, durv, notes, empty=False):
    b = gp.Beat(voice, notes=[], duration=gp.Duration(durv, False), effect=gp.BeatEffect())
    b.start = start
    b.status = gp.BeatStatus.empty if empty else gp.BeatStatus.normal
    if not empty:
        for midi, sn in notes:
            b.notes.append(gp.Note(beat=b, value=midi, velocity=gp.Velocities.default,
                                   string=sn, type=gp.NoteType.normal))
    return b

def empty_one(v1, base):
    v1.beats = [mk_beat(v1, base, 1, [], empty=True)]

def bar_to_midi(b, lo, hi):
    """ABC 바 -> [(midi,string)]. rest면 None. 음역 [lo,hi] 로 옥타브 정규화."""
    s = re.sub(r'"[^"]*"', '', b)
    if s.strip() in ('Z','Z4','Z2','Z|','Z4|','Z2|','') or s.strip().startswith('z'):
        return None
    toks = re.findall(r'([_^=]*)([A-Ga-g])(,*)', s)
    toks = [t for t in toks if t[1] not in 'Z']
    out = []
    for acc, n, com in toks:
        midi = abc_to_midi(acc, n, com)
        while midi > hi: midi -= 12
        while midi < lo: midi += 12
        sn, _ = str_fret(midi)
        out.append((midi, sn))
    return out or None

song = gp.Song(title="For the Sake of Love (Symphonic Metal Full)",
               artist="Kim Jong-hwan", album="YuE2 / arr. Hermes",
               words="Kim Jong-hwan", music="Kim Jong-hwan", tab="Hermes",
               tempoName="Metal", tempo=BPM)
song.measureHeaders = [
    gp.MeasureHeader(number=i + 1, start=(i + 1) * QT,
                     timeSignature=gp.TimeSignature(4, gp.Duration(4, False), [2, 2, 2, 2]))
    for i in range(NBARS)]

def mk_track(no, name, inst):
    tr = gp.Track(song, number=no, name=name, fretCount=24, offset=0)
    tr.strings = [gp.GuitarString(i + 1, TUNE_HIGH_TO_LOW[i]) for i in range(6)]
    tr.channel = gp.MidiChannel(channel=(no - 1), effectChannel=1, instrument=inst,
                                volume=104, balance=64, chorus=3, reverb=3,
                                phaser=0, tremolo=0, bank=121)
    tr.measures = []
    return tr

song.tracks = [mk_track(1, "Vocal (Melody)", 53),        # Voice Oohs
               mk_track(2, "Rhythm Guitar (Drop D)", 25),
               mk_track(3, "Lead Guitar (Lick/Solo)", 26)]

# ---- Track 0 Vocal ----
for i in range(NBARS):
    m = gp.Measure(song.tracks[0], song.measureHeaders[i])
    v0, v1 = gp.Voice(m), gp.Voice(m); m.voices = [v0, v1]
    base = (i + 1) * QT
    notes = bar_to_midi(VBAR[i], 48, 71)
    if notes:
        n = min(len(notes), 8); sel = notes[:n]
        for k in range(8):
            v0.beats.append(mk_beat(v0, base + k * 120, 8,
                                    [(sel[k][0], sel[k][1])] if k < n else []))
    else:
        for k in range(8):
            v0.beats.append(mk_beat(v0, base + k * 120, 8, []))
    empty_one(v1, base)
    song.tracks[0].measures.append(m)

# ---- Track 1 Rhythm ----
for i in range(NBARS):
    m = gp.Measure(song.tracks[1], song.measureHeaders[i])
    v0, v1 = gp.Voice(m), gp.Voice(m); m.voices = [v0, v1]
    base = (i + 1) * QT
    fr = power_fret(CODES[i])
    chord = [(OPEN[0] + fr, 6), (OPEN[1] + fr + 2, 5), (OPEN[2] + fr + 4, 4)]
    for k in range(8):
        v0.beats.append(mk_beat(v0, base + k * 60, 16, chord))
    empty_one(v1, base)
    song.tracks[1].measures.append(m)

# ---- Track 2 Lead ----
for i in range(NBARS):
    m = gp.Measure(song.tracks[2], song.measureHeaders[i])
    v0, v1 = gp.Voice(m), gp.Voice(m); m.voices = [v0, v1]
    base = (i + 1) * QT
    notes = bar_to_midi(LEAD[i], 50, 71)
    if notes:
        n = min(len(notes), 8); sel = notes[:n]
        for k in range(8):
            v0.beats.append(mk_beat(v0, base + k * 120, 8,
                                    [(sel[k][0], sel[k][1])] if k < n else []))
    else:
        for k in range(8):
            v0.beats.append(mk_beat(v0, base + k * 120, 8, []))
    empty_one(v1, base)
    song.tracks[2].measures.append(m)

out = "out/sarangeul_orchestral_transcribed.gp5"
gp.write(song, out)
print("WROTE", out, os.path.getsize(out), "bytes")
s2 = gp.parse(out)
print("tracks:", [t.name for t in s2.tracks])
print("voice0 8-beat all:", all(len(s2.tracks[ti].measures[mi].voices[0].beats) == 8
                                for mi in range(NBARS) for ti in range(3)))
vc = sum(1 for mi in range(NBARS) if s2.tracks[0].measures[mi].voices[0].beats[0].notes)
lc = sum(1 for mi in range(NBARS) if s2.tracks[2].measures[mi].voices[0].beats[0].notes)
print("vocal 실음 마디:", vc, " lead 실음 마디:", lc)
print("tuning:", [st.value for st in s2.tracks[0].strings], "tempo:", s2.tempo)
