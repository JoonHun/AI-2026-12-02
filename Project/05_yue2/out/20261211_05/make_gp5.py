# -*- coding: utf-8 -*-
"""gaseum_src.mid -> gaseum.gp5 — 마디마다 발음 슬롯에 16분 비트 1개, 빈 슬롯은 16분 쉼 비트.

이전 greedy 분해(점음표 섞음)는 왕복 시 Duration.time이 16분과 8분 사이에서
반올림 어긋나 슬롯이 미끄러졌다(drum 1076개 실측). 그래서 16분 단일 길도로 확정:
- note.value == fret, 드럼 value == kit 번호, 같은 비트 현 중복 금지
- Voice0 = 항상 16개 16분 비트 (발음 or 빈 비트=쉼). 슬롯 = 비트 인덱스
- MeasureHeader.start=(i+1)*16*SLOT_T, SLOT_T=120틱 (Duration.fromTime(120)이 16분으로 왕복됨을 확인)
- tripletFeel=none 직접 지정, 마커 없음, Bass ottavaBassa는 Beat 단위
왕복: (bar,slot,midi) 3중 키 결손/초과 == 0
"""
import sys, os
sys.path.insert(0, os.path.expanduser("~/Project/05_yue2/pipe"))
import guitarpro as gp
from midi_to_score import read_smf, snap, merge_sustains, infer_name, is_drums, is_bass

MID = os.path.join(os.path.dirname(__file__), "gaseum_src.mid")
OUT = os.path.join(os.path.dirname(__file__), "gaseum.gp5")
BPM = 72.0
TITLE = "Gaseum Malleul Jyo (Metal Ballad)"
NBAR = 76
SLOTS = 16
SLOT_T = 120          # 16분 1슬롯 틱
STD6 = [64, 59, 55, 50, 45, 40]
BASS4 = [43, 38, 33, 28, 0, 0]
KIT = {36: 6, 35: 6, 38: 5, 40: 5, 42: 4, 44: 4, 46: 2, 49: 3, 51: 1, 53: 1, 48: 3, 47: 2, 45: 1}

def pick_fret(midi, tun, used, nstr):
    best = None
    for idx in range(nstr):
        fr = midi - tun[idx]
        if 0 <= fr <= 22 and (idx + 1) not in used:
            if best is None or fr < best[1]:
                best = (idx + 1, fr)
    return best

tracks, tempo, div = read_smf(MID)
parts = []
for name, notes, prog, defprog in tracks:
    nm = infer_name(name, defprog, notes)
    sn = snap(notes, div, tempo if tempo else BPM, BPM)
    if not is_drums(nm):
        sn = merge_sustains(sn)
    parts.append({"name": nm, "snapped": sn})
    print(f"[{nm}] snapped={len(sn)}")

song = gp.Song(title=TITLE, artist="Kim Jong-hwan", album="YuE2",
               words="Kim Jong-hwan", music="Kim Jong-hwan", tab="Hermes",
               tempoName="Metal Ballad", tempo=int(round(BPM)))
song.measureHeaders = [
    gp.MeasureHeader(number=i + 1, start=(i + 1) * SLOTS * SLOT_T,
                     timeSignature=gp.TimeSignature(4, gp.Duration(4, False), [2, 2, 2, 2]),
                     tripletFeel=gp.TripletFeel.none)
    for i in range(NBAR)]
song.tracks = []
for no, p in enumerate(parts, start=1):
    name = p["name"]; d = is_drums(name); b = is_bass(name)
    tr = gp.Track(song, number=no, name=name, fretCount=24, offset=0)
    tuning = [0] * 6 if d else (BASS4 if b else STD6)
    tr.strings = [gp.GuitarString(i + 1, tuning[i]) for i in range(6)]
    inst = 0 if d else (33 if b else 25)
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
        base = mi * SLOTS * SLOT_T
        slots = by.get(mi, {})
        for s in range(16):
            bt = gp.Beat(v0, notes=[], duration=gp.Duration(16, False),
                         effect=gp.BeatEffect())
            bt.start = base + s * SLOT_T
            bt.status = gp.BeatStatus.normal
            if b:
                bt.octave = gp.Octave.ottavaBassa
            used = set()
            for midi in sorted(set(slots.get(s, ()))):
                if d:
                    sn_ = KIT.get(midi, 4)
                    tries = 0
                    while sn_ in used and tries < 6:
                        sn_ = 6 if sn_ <= 1 else sn_ - 1
                        tries += 1
                    used.add(sn_)
                    fr = midi
                else:
                    tun = BASS4 if b else STD6
                    sf = pick_fret(midi, tun, used, 4 if b else 6)
                    if not sf:
                        continue
                    used.add(sf[0])
                    sn_, fr = sf
                bt.notes.append(gp.Note(beat=bt, value=int(fr),
                                        velocity=gp.Velocities.default,
                                        string=sn_, type=gp.NoteType.normal))
            v0.beats.append(bt)
        e = gp.Beat(v1, notes=[], duration=gp.Duration(4, False), effect=gp.BeatEffect())
        e.start = base
        e.status = gp.BeatStatus.empty
        v1.beats = [e]
        tr.measures.append(m)
    song.tracks.append(tr)
gp.write(song, OUT)
print("WROTE", OUT, os.path.getsize(OUT))

# ---- 왕복 검증: 슬롯 = Voice0 비트 인덱스 (16분 단일 길이라 누적 불필요) ----
song2 = gp.parse(OUT)
ok = True
print("tracks:", len(song2.tracks), "headers:", len(song2.measureHeaders))
for tr in song2.tracks:
    name = tr.name
    src = next(p for p in parts if p["name"] == name)
    b = is_bass(name); d = is_drums(name)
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
                if 0 <= si < NBAR * SLOTS}
    missing = src_keys - got
    extra = got - src_keys
    print(f"[{name}] src={len(src_keys)} got={len(got)} missing={len(missing)} extra={len(extra)}")
    if missing or extra:
        ok = False
        print("   missing:", sorted(missing)[:8])
        print("   extra:", sorted(extra)[:8])
print("GP5 ROUNDTRIP", "PASS" if ok else "FAIL")
