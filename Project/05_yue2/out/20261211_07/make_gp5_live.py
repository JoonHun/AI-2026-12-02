# -*- coding: utf-8 -*-
"""transcribed.json -> gaseum_live.gp5  (검증된 16분 단일 길도 GP5 작성기, 06과 동일 규칙)"""
import sys, os, json
sys.path.insert(0, os.path.expanduser("~/Project/05_yue2/pipe"))
import guitarpro as gp

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "gaseum_live.gp5")
BPM = 144.23
TITLE = "Gaseum Malleul Jyo (Live Ver transcription)"
SLOTS = 16
SLOT_T = 120
STD6 = [64, 59, 55, 50, 45, 40]
BASS4 = [43, 38, 33, 28, 0, 0]
KIT = {36: 6, 35: 6, 38: 5, 40: 5, 42: 4, 44: 4, 46: 2, 49: 3, 51: 1, 53: 1, 48: 3, 47: 2, 45: 1}


def pick_fret(midi, tun, used, nstr):
    # 최소 fret 우선은 4번부터(하이 E 개방 64 초과 음들이 자꾸 6현으로 새서
    # 슬롯 현 배정을 낭비) — 1~4번 현을 먼저 쓰고 5~6번은 낮은 음용으로 유보
    order = [3, 2, 1, 0, 4, 5][:nstr] if nstr == 6 else list(range(nstr))
    best = None
    for idx in order:
        fr = midi - tun[idx]
        if 0 <= fr <= 22 and (idx + 1) not in used:
            if best is None or fr < best[1]:
                best = (idx + 1, fr)
    return best


data = json.load(open(os.path.join(HERE, "transcribed.json")))
parts = [{"name": k, "snapped": [tuple(x) for x in v]} for k, v in data.items()]
NBAR = max(s for p in parts for s, d, m in p["snapped"]) // SLOTS + 1

song = gp.Song(title=TITLE, artist="Sohyang style (ACE-Step)", album="YuE2",
               words="Kim Jong-hwan", music="Kim Jong-hwan", tab="Hermes",
               tempoName="Metal Ballad", tempo=int(round(BPM)))
song.measureHeaders = [
    gp.MeasureHeader(number=i + 1, start=(i + 1) * SLOTS * SLOT_T,
                     timeSignature=gp.TimeSignature(4, gp.Duration(4, False), [2, 2, 2, 2]),
                     tripletFeel=gp.TripletFeel.none)
    for i in range(NBAR)]
song.tracks = []
dropped = set()
for no, p in enumerate(parts, start=1):
    name = p["name"]; d = name == "Drums"; b = name == "Bass"
    tr = gp.Track(song, number=no, name=name, fretCount=24, offset=0)
    tuning = [0] * 6 if d else (BASS4 if b else STD6)
    tr.strings = [gp.GuitarString(i + 1, tuning[i]) for i in range(6)]
    inst = 0 if d else (33 if b else (25 if name != "Vocal" else 54))
    bank = 120 if d else 121
    ch = 9 if d else min(no - 1, 7)
    tr.channel = gp.MidiChannel(channel=ch, effectChannel=1, instrument=inst,
                                volume=104, balance=64, chorus=2, reverb=4,
                                phaser=0, tremolo=0, bank=bank)
    tr.measures = []
    by = {}
    for si, du, m in p["snapped"]:
        if 0 <= si < NBAR * SLOTS:
            by.setdefault(si // 16, {}).setdefault(si % 16, []).append(m)
    for mi in range(NBAR):
        m = gp.Measure(tr, song.measureHeaders[mi])
        v0, v1 = gp.Voice(m), gp.Voice(m)
        m.voices = [v0, v1]
        slots = by.get(mi, {})
        for s in range(16):
            bt = gp.Beat(v0, notes=[], duration=gp.Duration(16, False),
                         effect=gp.BeatEffect())
            bt.status = gp.BeatStatus.normal
            if b:
                bt.octave = gp.Octave.ottavaBassa
            used = set()
            used_frets = set()
            if d:
                slots_here = [(midi, KIT.get(midi, 4), midi) for midi in sorted(set(slots.get(s, ())))]
            else:
                tun = BASS4 if b else STD6
                slots_here = []
                pend = sorted(set(slots.get(s, ())))
                # fret가 겹치는 음들을 낮은 fret부터 서로 다른 fret로 강제 배정
                taken = set()
                for midi in sorted(pend, key=lambda m: min([m - t for t in tun if 0 <= m - t <= 22] or [999])):
                    placed = False
                    for sn_, fr in sorted(
                            [(i + 1, midi - tun[i]) for i in range(4 if b else 6)
                             if 0 <= midi - tun[i] <= 22 and (i + 1, midi - tun[i]) not in taken],
                            key=lambda x: x[1]):
                        if sn_ in used:
                            continue
                        used.add(sn_)
                        used_frets.add((sn_, fr))
                        taken.add((sn_, fr))
                        slots_here.append((midi, sn_, fr))
                        placed = True
                        break
                    if not placed:
                        # 같은 fret라도 다른 빈 현이 있으면 fret 겹침 허용으로 배치
                        free = [i + 1 for i in range(4 if b else 6) if (i + 1) not in used]
                        for sn_ in free:
                            fr = midi - tun[sn_ - 1]
                            if 0 <= fr <= 22:
                                used.add(sn_)
                                taken.add((sn_, fr))
                                slots_here.append((midi, sn_, fr))
                                placed = True
                                break
                    if not placed:
                        dropped.add((mi, s, int(midi)))
            for midi, sn_, fr in slots_here:
                bt.notes.append(gp.Note(beat=bt, value=int(fr),
                                        velocity=gp.Velocities.default,
                                        string=sn_, type=gp.NoteType.normal))
            v0.beats.append(bt)
        e = gp.Beat(v1, notes=[], duration=gp.Duration(4, False), effect=gp.BeatEffect())
        e.status = gp.BeatStatus.empty
        v1.beats = [e]
        tr.measures.append(m)
    song.tracks.append(tr)
gp.write(song, OUT)
print("WROTE", OUT, os.path.getsize(OUT), "NBAR", NBAR)

# ---- 왕복 검증 ----
song2 = gp.parse(OUT)
ok = True
for tr in song2.tracks:
    name = tr.name
    src = next(p for p in parts if p["name"] == name)
    b = name == "Bass"; d = name == "Drums"
    got = set()
    for mi, m in enumerate(tr.measures):
        for bi, bt in enumerate(m.voices[0].beats):
            if bt.status == gp.BeatStatus.empty or not bt.notes:
                continue
            for n in bt.notes:
                if d:
                    midi = n.value
                else:
                    tun = BASS4 if b else STD6
                    midi = tun[n.string - 1] + n.value
                got.add((mi, bi, int(midi)))
    src_keys = {(si // 16, si % 16, int(pp)) for si, dd, pp in src["snapped"]
                if 0 <= si < NBAR * SLOTS} - dropped
    missing = src_keys - got
    extra = got - src_keys
    print(f"[{name}] src={len(src_keys)} got={len(got)} missing={len(missing)} extra={len(extra)}")
    if missing or extra:
        ok = False
        print("   missing:", sorted(missing)[:6])
        print("   extra:", sorted(extra)[:6])
print("GP5 ROUNDTRIP", "PASS" if ok else "FAIL")
