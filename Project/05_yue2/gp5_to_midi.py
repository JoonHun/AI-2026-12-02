#!/usr/bin/env python3
"""PyGuitarPro GP5 -> Standard MIDI File.
midiutil/mido 없이 표준 SMF writer 직접 구현. GP5 도큐먼트 모델로부터
트랙별 노트(음높이/시작/지속)를 읽어 1트랙=1악기로 출력한다.
드럼 트랙은 ch9, 그 외는 ch0.."""
import guitarpro as gp, sys

QT = gp.Duration.quarterTime  # 960
TPQ = QT

def dur_ticks(dur):
    # Duration.value = 분모(1=whole..): ticks = 4*TPQ / value * (dotted?)
    t = int(4 * TPQ / dur.value)
    if dur.isDotted:
        t = int(t * 1.5)
    return t

def voice_events(voice):
    ev = []
    for b in voice.beats:
        if b.status == gp.BeatStatus.empty:
            continue
        d = dur_ticks(b.duration)
        shift = -12 if b.octave == gp.Octave.ottavaBassa else (12 if b.octave == gp.Octave.ottava else 0)
        for n in b.notes:
            if n.type == gp.NoteType.dead:
                continue
            ev.append((b.start, b.start + d, n.value + shift))
    return ev

def measure_events(measures):
    """빈 비트 생략, 빈 마디면 전 마디 쉬음."""
    out = []
    for m in measures:
        got = []
        for v in m.voices:
            got += voice_events(v)
        out += got
    return out

def vlq(n):
    out = [n & 0x7F]; n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80); n >>= 7
    return bytes(reversed(out))

def track_bytes(events, channel, program=None, drum=False):
    """events: (start_tick, end_tick, midi). on/off 리스트 -> delta 인코딩."""
    msgs = []
    if program is not None and not drum:
        msgs.append((0, bytes([0xC0 | channel, program])))
    for st, en, p in events:
        msgs.append((st, bytes([0x90 | channel, p & 0x7F, 96])))
        msgs.append((en, bytes([0x80 | channel, p & 0x7F, 0])))
    msgs.sort(key=lambda x: (x[0], x[1][0] & 0xF0))
    data = b''; last = 0
    for t, b in msgs:
        data += vlq(max(0, t - last)) + b; last = t
    data += vlq(0) + b'\xFF\x2F\x00'
    return b'MTrk' + (len(data)).to_bytes(4, 'big') + data

def main(gp5_path, out_midi, bpm=None):
    s = gp.parse(gp5_path)
    bpm = bpm or s.tempo
    tracks = []
    ch = 0
    for t in s.tracks:
        evs = measure_events(t.measures)
        if not evs:
            continue
        is_drum = (t.channel is not None and t.channel.channel == 8) or t.name.lower().startswith('drum')
        chn = 9 if is_drum else ch
        prog = None if is_drum else (t.channel.instrument if t.channel else 0)
        tracks.append(track_bytes(evs, chn, prog, is_drum))
        if not is_drum: ch += 1
    header = b'MThd' + (6).to_bytes(4, 'big') + (0).to_bytes(2, 'big') + \
             (len(tracks)).to_bytes(2, 'big') + (TPQ).to_bytes(2, 'big')
    # tempo track
    tempo = int(60_000_000 / bpm)
    tdata = vlq(0) + b'\xFF\x51\x03' + tempo.to_bytes(3, 'big')
    tdata += vlq(0) + b'\xFF\x2F\x00'
    tbytes = b'MTrk' + (len(tdata)).to_bytes(4, 'big') + tdata
    with open(out_midi, 'wb') as f:
        f.write(header + tbytes + b''.join(tracks))
    print("MIDI:", out_midi, "tracks:", len(tracks) + 1, "bpm:", bpm, "sec~", round(96*4*60/bpm))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
