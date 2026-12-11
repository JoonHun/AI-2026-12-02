#!/usr/bin/env python3
# 「사랑을 위하여」 (orchestral) 기타 편곡 생성기
#  - Guitar Pro 5 바이너리 (.gp5): 6현 Drop D, 리프+파워코드+솔로
#  - Guitar Pro 3 바이너리 (.gp3): 호환용 폴백
#  - MusicXML (.musicxml): 오선+TAB (MuseScore/GP 모두 열음)
# 참고: GP5 포맷 = Song -> [instruments 21] -> Tracks -> Measures(1-based) -> Beams -> Voices -> Bars -> Beats
#      모든 필드 리틀 엔디안. 문자열 = len(uchar) + bytes(latin-1).
import struct, math

BPM = 92
BEATS_PER_MEASURE = 4
SUBDIV = 4                      # 16분음표 기준 (voice beat = subdivision)
TONIC = "D#m"

# 코드 -> (루트 MIDI, 5번줄 기준 기타 핑거링 [6,5,4,3,2,1] 프렛) Drop D
CHORD_RIFF = {
    "D#m": (39, [4, 4, 4, 6, 6, 4]),
    "C#":  (37, [2, 2, 2, 4, 4, 2]),
    "B":   (35, [0, 0, 0, 2, 2, 0]),
    "F#":  (42, [4, 4, 4, 6, 6, 4]),   # 6번줄 D# 루트 = F#m 계열 루트
    "A#":  (34, [6, 6, 6, 8, 8, 6]),
    "C#/E#": (37, [2, 2, 2, 4, 4, 2]),
}
CHORD_POWERS = {
    "D#m": (39, [(4, 4, 4)]),         # 6-5-4줄 파워코드 (6번줄 D,D# 허용)
    "C#":  (37, [(2, 2, 2)]),
    "B":   (35, [(0, 0, 0)]),
    "F#":  (42, [(4, 4, 4)]),
    "A#":  (34, [(6, 6, 6)]),
    "C#/E#": (37, [(2, 2, 2)]),
}

# 16마디 골격 (orchestral ABC 코드 진행과 정합)
FORM = ["D#m", "C#", "B", "D#m"] * 3 + ["F#", "C#/E#", "D#m", "B"] * 2  # 20마디
TOTAL_MEAS = 20

# ============================ GP5 작성기 ============================
class W:
    def __init__(self): self.b = bytearray()
    def u8(self, v): self.b.append(v & 0xFF)
    def u16(self, v): self.b += struct.pack("<H", v & 0xFFFF)
    def u32(self, v): self.b += struct.pack("<I", v & 0xFFFFFFFF)
    def s(self, v):
        e = v.encode("latin-1", "replace")
        self.u8(len(e)); self.b += e
    def bytes(self, n): self.b += bytes(n)

def gp5_text_len(n): return struct.pack("<H", n)

def make_gp5(path):
    w = W()
    # ---- Song ----
    w.s("사랑을 위하여 (Symphonic Metal / orchestral)")      # title
    w.s("YuE2 / arrange: Hermes")                            # subtitle
    w.s("Kim Jong-hwan")                                     # artist
    w.s("AI Arrangement")                                    # album
    w.u32(1); w.u32(1); w.u32(1)                             # words, music, copyright
    w.u32(0)                                                 # tab
    w.s("Drop D power chords, palm-mute riffs, orchestral metal")  # instructions
    w.u32(55)                                                # notes (notices)
    w.u16(1); w.u32(0); w.u32(0); w.u32(0)                   # rep1, tempo, keyoffset, octave
    w.u8(0)                                                  # master volume etc (gerv master flags)
    w.u32(0); w.u32(0); w.u32(0)
    w.bytes(10)                                              # reserved
    # 21 instruments (Rhythm=0, Chord=1..20). Minimal sane set.
    def instr(i):
        w.s("Guitar")           # name
        w.s("")                 # short
        w.s("")                 # lyrics
        w.u8(25); w.u16(0); w.u16(0); w.u16(0); w.u8(0)
        w.u8(0); w.u16(120); w.u16(0); w.u16(0)             # vol,chorus,reverb
        w.u16(0); w.u16(0)                                  # phaser, trem
        w.u32(0)                                            # flags (no variation)
        w.u16(i)                                            # instrument id
    instr(25)                                               # rhythm
    for i in range(1, 21): instr(i)
    # default tunings per track set later
    w.bytes(4)                                              # reserved / rse
    w.bytes(4)                                              # even more

    # ---- Tracks ----
    tracks = [
        ("Rhythm Guitar (Drop D)", 40),
        ("Lead / Solo Guitar",     40),
    ]
    w.u32(len(tracks))
    for name, inst in tracks:
        pass  # placeholder; tracks written below after measure loop
    # We'll write measures first, then tracks. GP5 layout is:
    # song header (instruments) -> tracks(N) each -> measures(N) each -> (track,measure) pairs -> page/system setup
    # Re-do: real GP5 order = instruments, tracks, measures, (measure,track) pairs, setup.
    return None  # replaced by gp5_gen below

# The naive builder above is fragile. Use a clean, spec-ordered builder instead.
# ====================================================================
