# -*- coding: utf-8 -*-
"""4트랙 SMF를 직접 쓴다 (채널 분리 + 테일 없음 — pretty_midi write의 오프셋 문제 회피).

규칙(스킬 준수): delta 단조 증가, ntr=실제 MTrk 수, slot->tick = slot*(DIV//4) 정수 곱,
note-off = start+duration, 노트 테일 금지(note-off를 slot 경계에 꼭 맞춘다),
악기 이름 TRAK 명 + 트랙별 독립 채널(채널 공유 시 노트 혼입).
"""
import struct
import sys, os

BPM = 72
DIV = 480
SLOT = DIV // 4
SEED = 20181127

sys.path.insert(0, os.path.dirname(__file__))
import compose_gaseum as C  # noqa

def vlq(n):
    assert n >= 0
    out = bytes([n & 0x7F])
    n >>= 7
    while n:
        out = bytes([(n & 0x7F) | 0x80]) + out
        n >>= 7
    return out

def track_bytes(events):
    body = b""
    last = 0
    for tick, payload in events:
        assert tick >= last, (tick, last)
        body += vlq(tick - last) + payload
        last = tick
    body += vlq(0) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(body)) + body

def note_events(notes, ch):
    """(slot_start, slot_dur, pitch, vel) -> 정렬된 on/off (off 우선)."""
    ev = []
    for st, du, p, v in notes:
        st_t, en_t = st * SLOT, (st + du) * SLOT
        ev.append((st_t, bytes([0x90 | ch, p, v])))
        ev.append((en_t, bytes([0x80 | ch, p, 0x00])))
    ev.sort(key=lambda x: (x[0], 0 if x[1][0] & 0xF0 == 0x80 else 1, x[1][1]))
    return ev

def meta_track(tempo_bpm):
    us = round(60e6 / tempo_bpm)
    ev = [(0, b"\xff\x58\x04\x04\x02\x18\x08"),
          (0, b"\xff\x51\x03" + struct.pack(">I", us)[1:])]
    return track_bytes(ev)

def track(prog, name, notes, ch):
    ev = [(0, b"\xff\x03" + vlq(len(name)) + name.encode()),
          (0, bytes([0xC0 | ch, prog]))]
    ev += note_events(notes, ch)
    return track_bytes(ev)

def notes_of(t):
    out = []
    for n in t.notes:
        st = int(round(n.start / SLOT))
        du = max(1, int(round(n.duration / SLOT)))
        assert st + du <= C.NBAR * 16, (t.name, st, du)
        out.append((st, du, n.pitch, n.velocity))
    return out

def main(out="src.mid"):
    trs = [C.lead_track(), C.rhythm_track(), C.bass_track(), C.drums_track(), C.vocal_track()]
    progs = [27, 26, 34, 0, 53]
    chs = [0, 1, 2, 9, 4]      # 드럼은 ch9
    chunks = [meta_track(BPM)]
    for t, pr, ch in zip(trs, progs, chs):
        chunks.append(track(pr, t.name, notes_of(t), ch))
    hdr = b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), DIV)
    with open(out, "wb") as f:
        f.write(hdr + b"".join(chunks))
    print("WROTE", out, os.path.getsize(out), "tracks=", len(chunks))
    from midi_to_score import read_smf, snap, infer_name  # noqa
    tracks, tempo, div = read_smf(out)
    total = 0
    for name, notes, prog, dp in tracks:
        nm = infer_name(name, dp, notes)
        sn = snap(notes, div, 72.0, 72.0)
        bars = {s // 16 for s, _, _ in sn}
        total += len(sn)
        print(f"  [{nm}] snap={len(sn)} bars={len(bars)}")
    return total

if __name__ == "__main__":
    main()
