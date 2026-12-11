#!/usr/bin/env python3
# 「사랑을 위하여」 (orchestral 기반) 기타 편곡 -> MusicXML + ABC 생성
# 오선(스태프)+TAB 동시. Drop D(6번줄 D), D#m-C#-B-F# 파워코드/리프/솔로.
import os
from music21 import (stream, note, clef, key, meter, tempo, chord,
                     metadata, layout)

BPM = 92
FORM = (["D#m", "D#m", "C#", "B"] * 2
        + ["F#", "F#", "C#/E#", "C#/E#", "D#m", "D#m", "B", "B"]
        + ["D#m", "C#", "B", "D#m"])
assert len(FORM) == 20

# Drop D 개방현 MIDI: 6번줄 D2, 5 A2, 4 D3, 3 G3, 2 B3, 1 E4
DROPD = [40, 45, 50, 55, 59, 64]
# 파워코드 핑거링 (6,5,4,3,2,1) — 루트 6번줄(D드롭) 기준
POWER = {
    "D#m": [4, 4, 4, 6, 6, 4],
    "C#":  [2, 2, 2, 4, 4, 2],
    "B":   [0, 0, 0, 2, 2, 0],
    "F#":  [4, 4, 4, 6, 6, 4],
    "C#/E#": [2, 2, 2, 4, 4, 2],
}
# 솔로 (D# minor 펜토, MIDI) 마디당 8분 x8
SOLO = {
    8:  [75, 71, 70, 68, 67, 65, 63, 65],
    9:  [75, 75, 71, 75, 70, 68, 70, 71],
    10: [70, 68, 67, 65, 63, 65, 67, 68],
    11: [71, 70, 68, 67, 65, 63, 62, 63],
    16: [75, 71, 70, 71, 75, 78, 75, 71],  # 코러스 하이라이트
}

def power_chord(c):
    f = POWER[c]
    return chord.Chord([DROPD[0] + f[0], DROPD[1] + f[1], DROPD[2] + f[2]])

def make_score():
    s = stream.Score()
    s.insert(0, tempo.MetronomeMark(number=BPM))
    md = metadata.Metadata()
    md.title = "사랑을 위하여 (Symphonic Metal / orchestral)"
    md.composer = "arr. Hermes (YuE2)"
    s.insert(0, md)

    # Rhythm
    rg = stream.Part(partName="Rhythm Guitar (Drop D)")
    for i, c in enumerate(FORM):
        m = stream.Measure(number=i + 1)
        m.append(clef.TabClef())
        m.append(key.KeySignature(-5))  # D#m ~ 6 flats-ish, display only
        pc = power_chord(c)
        pc.quarterLength = 1.0
        m.append(pc)
        for _ in range(6):
            c2 = power_chord(c); c2.quarterLength = 0.5; m.append(c2)
        rg.append(m)
    s.insert(0, rg)

    # Lead
    lg = stream.Part(partName="Lead / Solo Guitar")
    for i in range(20):
        m = stream.Measure(number=i + 1)
        m.append(clef.TabClef())
        pat = SOLO.get(i)
        if pat:
            for midi in pat:
                n = note.Note(); n.pitch.midi = midi; n.quarterLength = 0.5
                m.append(n)
        else:
            for _ in range(8):
                r = note.Rest(); r.quarterLength = 0.5; m.append(r)
        lg.append(m)
    s.insert(0, lg)
    layout.StaffGroup([rg, lg], symbol="brace", barTogether=True)
    return s

os.makedirs("out", exist_ok=True)
out = "out/sarangeul_orchestral_guitar.musicxml"
make_score().write("musicxml", out)
print("WROTE", out, os.path.getsize(out), "bytes")
