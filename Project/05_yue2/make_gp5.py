#!/usr/bin/env python3
# 「사랑을 위하여」 (orchestral) Guitar Pro 5 생성기 — PyGuitarPro (v9, 최종)
# Drop D(6=D2). D#m-C#-B-F# 파워코드 리듬 + D#m 펜토솔로 리드.
#
# [PyGuitarPro GP5 파서의 getBeat() 버그]
#  빈(=empty) 비트가 2개 이상이면 start가 같지 않아도 하나로 병합됨.
#  → 우회: 빈 voice1에는 빈 비트를 '1개'만 둔다(하프). 빈 마디(v0)는 8분 normal 무음비트로 채운다.
import guitarpro as gp

BPM = 92
OPEN = [40, 45, 50, 55, 59, 64]
POWER = {"D#m": (4, 4, 4), "C#": (2, 2, 2), "B": (0, 0, 0),
         "F#": (4, 4, 4), "C#/E#": (2, 2, 2)}
SOLO = {8:[75,71,70,68,67,65,63,65], 9:[75,75,71,75,70,68,70,71],
        10:[70,68,67,65,63,65,67,68], 11:[71,70,68,67,65,63,62,63],
        16:[75,71,70,71,75,78,75,71]}
FORM = (["D#m","D#m","C#","B"]*2 +
        ["F#","F#","C#/E#","C#/E#","D#m","D#m","B","B"] +
        ["D#m","C#","B","D#m"])
TUNE_HIGH_TO_LOW = [64, 59, 55, 50, 45, 40]
QT = gp.Duration.quarterTime  # 960

def str_for_midi(midi):
    for si, op in enumerate(OPEN):
        if 0 <= (midi - op) <= 15:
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

song = gp.Song(title="For the Sake of Love (Symphonic Metal)",
               artist="Kim Jong-hwan", album="YuE2 / arr. Hermes",
               words="Kim Jong-hwan", music="Kim Jong-hwan", tab="Hermes",
               tempoName="Metal", tempo=BPM)
song.measureHeaders = [
    gp.MeasureHeader(number=i + 1, start=(i + 1) * QT,
                     timeSignature=gp.TimeSignature(4, gp.Duration(4, False), [2, 2, 2, 2]))
    for i in range(20)
]

def mk_track(no, name):
    tr = gp.Track(song, number=no, name=name, fretCount=24, offset=0)
    tr.strings = [gp.GuitarString(i + 1, TUNE_HIGH_TO_LOW[i]) for i in range(6)]
    tr.channel = gp.MidiChannel(channel=(no - 1), effectChannel=1, instrument=25,
                                volume=104, balance=64, chorus=3, reverb=3,
                                phaser=0, tremolo=0, bank=121)
    tr.measures = []
    return tr

song.tracks = [mk_track(1, "Rhythm Guitar (Drop D)"),
               mk_track(2, "Lead / Solo Guitar")]

def empty_one(v1, base):
    v1.beats = [mk_beat(v1, base, 1, [], empty=True)]  # 단일 빈 비트 (whole)

# Rhythm
for i in range(20):
    m = gp.Measure(song.tracks[0], song.measureHeaders[i])
    v0, v1 = gp.Voice(m), gp.Voice(m); m.voices = [v0, v1]
    base = (i + 1) * QT
    for k in range(8):
        v0.beats.append(mk_beat(v0, base + k * 60, 16,
            [(OPEN[o] + f, 6 - o) for o, f in enumerate(POWER[FORM[i]])]))
    empty_one(v1, base)
    song.tracks[0].measures.append(m)

# Lead
for i in range(20):
    m = gp.Measure(song.tracks[1], song.measureHeaders[i])
    v0, v1 = gp.Voice(m), gp.Voice(m); m.voices = [v0, v1]
    base = (i + 1) * QT
    pat = SOLO.get(i)
    if pat:
        for k, midi in enumerate(pat):
            sn, _ = str_for_midi(midi)
            v0.beats.append(mk_beat(v0, base + k * 120, 8, [(midi, sn)]))
    else:
        # 빈 마디: 8분 normal(음표 없음=무음) x8 → 4박, getBeat 회피
        for k in range(8):
            v0.beats.append(mk_beat(v0, base + k * 120, 8, []))
    empty_one(v1, base)
    song.tracks[1].measures.append(m)

out = "out/sarangeul_orchestral_guitar.gp5"
gp.write(song, out)
import os
print("WROTE", out, os.path.getsize(out), "bytes")
s2 = gp.parse(out)
print("voice0 8-beat all:", all(len(s2.tracks[ti].measures[mi].voices[0].beats) == 8
                                for mi in range(20) for ti in (0, 1)))
r = s2.tracks[0].measures[0].voices[0].beats
print("m1 rhythm beats=%d notes/b0=%d midi0=%s" % (len(r), len(r[0].notes), [n.value for n in r[0].notes]))
l9 = s2.tracks[1].measures[8].voices[0].beats
print("m9 lead beats=%d midi=%s" % (len(l9), [x.notes[0].value if x.notes else 'r' for x in l9]))
print("tuning:", [st.value for st in s2.tracks[0].strings], "tempo:", s2.tempo)
