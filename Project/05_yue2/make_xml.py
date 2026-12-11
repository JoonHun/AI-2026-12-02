#!/usr/bin/env python3
# 「사랑을 위하여」 (orchestral) MusicXML 생성기 — music21
# 오선(표준 악보) + TAB 동시. Drop D(6=D2), D#m-C#-B-F# 파워코드 리듬 + 펜토솔로 리드.
# PyGuitarPro가 F#을 D#m으로 처리한 것을 바로잡아 POWER에서 별도 정의.
import os
from music21 import (stream, note, chord as m21chord, clef, key, meter,
                     tempo, metadata, layout)

BPM = 92
OPEN = [40, 45, 50, 55, 59, 64]     # low->high D2 A2 D3 G3 B3 E4
# 파워코드 (6,5,4번줄) 프렛
POWER = {
    "D#m":   (4, 4, 4),   # D# A# D#  (midi 44,49,54)
    "C#":    (2, 2, 2),   # C# G# C#  (42,47,52)
    "B":     (0, 0, 0),   # B  F# B   (40,45,50)
    "F#":    (4, 4, 6),   # D# A# C#  -> F#m 계열 루트포지션 (44,49,56)
    "C#/E#": (2, 2, 2),
}
SOLO = {8:[75,71,70,68,67,65,63,65], 9:[75,75,71,75,70,68,70,71],
        10:[70,68,67,65,63,65,67,68], 11:[71,70,68,67,65,63,62,63],
        16:[75,71,70,71,75,78,75,71]}
FORM = (["D#m","D#m","C#","B"]*2 +
        ["F#","F#","C#/E#","C#/E#","D#m","D#m","B","B"] +
        ["D#m","C#","B","D#m"])

def str_for_midi(midi):
    for si, op in enumerate(OPEN):
        if 0 <= (midi - op) <= 15:
            return (6 - si, midi - op)
    return (6, midi - OPEN[0])

def build():
    s = stream.Score()
    s.insert(0, tempo.MetronomeMark(number=BPM))
    md = metadata.Metadata()
    md.title = "사랑을 위하여 (Symphonic Metal / orchestral)"
    md.composer = "Kim Jong-hwan / arr. Hermes (YuE2)"
    s.insert(0, md)

    rg = stream.Part()
    rg.partName = "Rhythm Guitar (Drop D)"
    for i, code in enumerate(FORM):
        m = stream.Measure(number=i + 1)
        m.append(clef.TabClef())
        m.append(key.KeySignature(-5))  # D#m 표기(표시용)
        frets = POWER[code]
        for _ in range(8):
            c = m21chord.Chord([OPEN[0] + frets[0], OPEN[1] + frets[1], OPEN[2] + frets[2]])
            c.quarterLength = 0.5
            # TAB용 string/fret 부여
            for pi, si in enumerate([0, 1, 2]):
                c.pitches[pi].stringNumber = 6 - si
                c.pitches[pi].stringFretChange = True
                c.pitches[pi].displayLocation = True
            m.append(c)
        rg.append(m)
    s.insert(0, rg)

    lg = stream.Part()
    lg.partName = "Lead / Solo Guitar"
    for i in range(20):
        m = stream.Measure(number=i + 1)
        m.append(clef.TabClef())
        pat = SOLO.get(i)
        if pat:
            for midi in pat:
                n = note.Note(); n.pitch.midi = midi; n.quarterLength = 0.5
                sn, fr = str_for_midi(midi)
                n.pitch.stringNumber = sn
                n.pitch.stringFretChange = True
                m.append(n)
        else:
            r = note.Rest(); r.quarterLength = 4.0; m.append(r)
        lg.append(m)
    s.insert(0, lg)
    layout.StaffGroup([rg, lg], symbol="brace", barTogether=True)
    return s

os.makedirs("out", exist_ok=True)
out = "out/sarangeul_orchestral_guitar.musicxml"
build().write("musicxml", out)
print("WROTE", out, os.path.getsize(out), "bytes")
# 왕복 검증
from music21 import converter
s2 = converter.parse(out)
for pi, p in enumerate(s2.parts):
    print(f"part{pi} '{p.partName}' measures={len(p.getElementsByClass('Measure'))}")
