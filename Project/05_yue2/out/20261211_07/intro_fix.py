# -*- coding: utf-8 -*-
"""intro_fix.py (v10) — Lead 결손 복원.

실측 근거:
- 리듬 파트에 60+ 단음 슬롯 120개(파워코드 상단음 아닌 솔로 후보) — YIN 재확인 11개 확정.
- 순수 솔로 마디(bar28)는 지배 피치(74)가 41%로 50% 미달 → 지배 피치 임계 0.35로 완화
  (단, YIN+RMS+piano-단음 라벨 3중 게이트 유지).
- bar1-3 기타 스템 RMS<0.01 → Lead 금지(피아노 리프 반주 실측).
"""
import os, json
import numpy as np
import librosa
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
BPM = 144.23
SLOTS = 16
SLOT_DUR = 60.0 / BPM / 4.0

import types
src = open(os.path.join(HERE, "transcribe_v2c.py")).read()
src = src.replace('if __name__ == "__main__":', 'if False:')
v2c = types.ModuleType("v2c")
v2c.__dict__["__file__"] = os.path.join(HERE, "transcribe_v2c.py")
exec(compile(src, "transcribe_v2c.py", "exec"), v2c.__dict__)
notes_from_bp = v2c.notes_from_bp
merge_sustains = v2c.merge_sustains
is_doublestroke = v2c.is_doublestroke


def main():
    d = json.load(open(os.path.join(HERE, "transcribed.json")))
    lead = [tuple(x) for x in d["Lead"]]
    rhythm = [tuple(x) for x in d["Rhythm"]]
    vox = [tuple(x) for x in d["Vocal"]]

    y, sr = librosa.load(os.path.join(HERE, "gaseum_full.wav"), sr=22050, mono=True)
    S = np.abs(librosa.stft(y, n_fft=2048))
    F = librosa.fft_frequencies(sr=sr, n_fft=2048)
    band = np.sqrt((S[(F >= 300) & (F <= 2400)] ** 2).sum(axis=0))
    hop = 512

    def slot_rms(s):
        a = int(s * SLOT_DUR * sr / hop)
        b = max(a + 1, int((s + 1) * SLOT_DUR * sr / hop))
        return float(band[a:b].max())

    def yin_med(s):
        seg = y[int(s * SLOT_DUR * sr):int((s + 1) * SLOT_DUR * sr)]
        if len(seg) < 8192:
            seg = np.pad(seg, (0, 8192 - len(seg)))
        r = librosa.yin(seg, fmin=130.0, fmax=1600.0, sr=sr, frame_length=4096)
        f0 = r[0] if isinstance(r, (tuple, list)) else r
        if len(f0) == 0:
            return None
        m = librosa.hz_to_midi(float(np.median(f0)))
        return m if 50 <= m <= 95 else None

    lead_bars = {s // SLOTS for s, dd, p in lead}
    leadss = {(s, p) for s, dd, p in lead}
    voxss = {(s, p) for s, dd, p in vox}
    vox_bars = {s // SLOTS for s, p in voxss}
    rhy_low_bars = {s // SLOTS for s, dd, p in rhythm if 40 <= p < 55}

    guitar = notes_from_bp(os.path.join(HERE, "bp_guitar", "guitar_basic_pitch.mid"), 55, 88)
    piano = notes_from_bp(os.path.join(HERE, "bp_piano", "piano_basic_pitch.mid"), 55, 88)
    other = notes_from_bp(os.path.join(HERE, "bp_other", "other_basic_pitch.mid"), 55, 88)
    g_slots = {(s, p) for s, dd, p in guitar}
    p_single = {}
    grp = {}
    for s, dd, p in piano + other:
        grp.setdefault(s, set()).add(p)
    for s, ps in grp.items():
        if len(ps) == 1:
            p_single[s] = next(iter(ps))

    # (D) 기타 무음 마디
    gy, _ = librosa.load(os.path.join(HERE, "stems/htdemucs_6s/gaseum_full/guitar.wav"),
                         sr=22050, mono=True, duration=8 * SLOTS * SLOT_DUR)
    g_rms = librosa.feature.rms(y=gy, frame_length=2048, hop_length=hop)[0]
    silent_bars = set()
    for b in range(8):
        a = int(b * SLOTS * SLOT_DUR * sr / hop)
        e = int((b + 1) * SLOTS * SLOT_DUR * sr / hop)
        seg = g_rms[a:e]
        if len(seg) and seg.max() < 0.01:
            silent_bars.add(b)

    promoted, bars_hit = [], set()

    def try_add(s, p, dd, require_guitar=False):
        if (s, p) in leadss:
            return False
        if require_guitar and (s, p) not in g_slots:
            return False
        if any(abs(s - s2) <= 1 and abs(p - p2) <= 2 for s2, p2 in voxss):
            return False
        m = yin_med(s)
        if m is None or abs(m - p) > 1.5:
            return False
        promoted.append((s, min(dd, SLOTS), p))
        bars_hit.add(s // SLOTS)
        return True

    # (A) 솔로 마디 지배 피치 라인 (임계 0.30; bar28 실측 0.41, 저밀도 솔로 구제)
    #     + (A2) 기타 주도 마디(guitar RMS≥0.02) Lead 저밀도(<4음) 보충
    gy_full, _ = librosa.load(os.path.join(HERE, "stems/htdemucs_6s/gaseum_full/guitar.wav"),
                              sr=22050, mono=True)
    g_rms_full = librosa.feature.rms(y=gy_full, frame_length=2048, hop_length=hop)[0]

    def guitar_bar_rms(b):
        a = int(b * SLOTS * SLOT_DUR * sr / hop)
        e = int((b + 1) * SLOTS * SLOT_DUR * sr / hop)
        seg = g_rms_full[a:e]
        return float(seg.mean()) if len(seg) else 0.0

    lead_density = {}
    for s, dd, p in lead:
        lead_density[s // SLOTS] = lead_density.get(s // SLOTS, 0) + 1

    per_bar = {}
    for s, dd, p in guitar + piano + other:
        per_bar.setdefault(s // SLOTS, {}).setdefault(s, []).append(p)
    for b, slots in sorted(per_bar.items()):
        guitar_driven = guitar_bar_rms(b) >= 0.02
        is_solo_bar = (b not in lead_bars and b not in vox_bars
                       and b not in rhy_low_bars and b not in silent_bars)
        sparse_lead = (guitar_driven and lead_density.get(b, 0) < 4
                       and b not in silent_bars)
        if not is_solo_bar and not sparse_lead:
            continue
        pitches = Counter(p for ps in slots.values() for p in set(ps))
        if not pitches:
            continue
        thr = np.percentile([slot_rms(s) for s in slots], 50)
        # 지배 피치 상위 2개까지 후보 (솔로 라인이 두 음역대 오가는 경우)
        doms = [p for p, n in pitches.most_common(2)
                if n / sum(pitches.values()) >= (0.30 if is_solo_bar else 0.25)]
        if not doms:
            continue
        for s, ps in slots.items():
            hit = [p for p in doms if p in set(ps)]
            if not hit or slot_rms(s) < thr:
                continue
            p = hit[0]
            dd = 1
            try_add(s, p, dd)

    # (B) 리듬 60+ 단음 중 YIN 재확인 → Lead 승격(기타 근거 필수)
    rhy_by_slot = {}
    for s, dd, p in rhythm:
        if p >= 60:
            rhy_by_slot.setdefault(s, []).append((p, dd))
    for s, lst in sorted(rhy_by_slot.items()):
        ps = sorted(set(p for p, _ in lst))
        if len(ps) != 1:
            continue
        b = s // SLOTS
        if b in vox_bars or b in silent_bars:
            continue
        p = ps[0]
        dd = max(dz for _, dz in lst)
        if (s, p) in g_slots or p_single.get(s) == p:
            if try_add(s, p, dd):
                pass

    lead = sorted(set(lead) | set(promoted))
    moved = {(s, p) for s, dd, p in promoted}
    rhythm = [t for t in rhythm if (t[0], t[2]) not in moved]

    byslot = {}
    for s, dd, p in lead:
        byslot.setdefault(s, []).append((dd, p))
    lead2 = []
    for s, lst in byslot.items():
        ps = sorted(p for _, p in lst)
        keep = ps if is_doublestroke(ps) else [max(ps)]
        dd = max(dz for dz, p in lst if p in keep)
        lead2 += [(s, dd, p) for p in keep]
    lead = merge_sustains(sorted(set(lead2)))
    rhythm = merge_sustains(rhythm)

    d["Lead"] = lead
    d["Rhythm"] = rhythm
    json.dump(d, open(os.path.join(HERE, "transcribed.json"), "w"))
    print(f"솔로 승격: {len(promoted)}음 / 마디 {sorted(x+1 for x in bars_hit)}")
    print(f"Lead 총 {len(lead)} / Rhythm 총 {len(rhythm)}")


if __name__ == "__main__":
    main()
