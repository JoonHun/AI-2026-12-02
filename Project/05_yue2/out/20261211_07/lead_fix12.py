# -*- coding: utf-8 -*-
"""lead_fix12.py — Lead 결손 복원 v12 (스템 자체 검증 + 지속음 라인 추적).

v11 실패 원인(실측 bar92): 믹스 YIN이 보컬(86)에 잠겨 기타 솔로(86 지속음)를
'불일치'로 오기각. → 믹스 YIN 폐기, **검증을 기타 스템 자체**로 교체:
 1. 기타 스템 노트(55-88)가 리듬(40-54)과 다른 슬롯에 발음되는 '솔로 라인' 후보.
 2. 스템 검증: 해당 (slot,pitch)의 guitar.wav 구간에서 YIN(130-1600)이
    pitch와 ±1.5반음 일치 OR 300-2400Hz 에너지가 그 마디 p40 이상.
 3. 라인 요건: 마디 내 기타 55+ 노트가 4개 슬롯 이상(지속음 포함) — 아르페지오
    리듬(43/50 반복)은 리듬 파트에 있고 55+가 아니므로 자동 제외.
 4. 리듬에 같은 (slot,pitch) 있으면 Lead로 승격(이관).
 5. bar1-3(기타 스템 무음 실측)은 금지.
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

    gy, sr = librosa.load(os.path.join(HERE, "stems/htdemucs_6s/gaseum_full/guitar.wav"),
                          sr=22050, mono=True)
    # 스템 에너지 (300-2400)
    S = np.abs(librosa.stft(gy, n_fft=2048))
    F = librosa.fft_frequencies(sr=sr, n_fft=2048)
    band = np.sqrt((S[(F >= 300) & (F <= 2400)] ** 2).sum(axis=0))
    hop = 512

    def slot_rms(s):
        a = int(s * SLOT_DUR * sr / hop)
        b = max(a + 1, int((s + 1) * SLOT_DUR * sr / hop))
        return float(band[a:b].max())

    def stem_yin(s):
        seg = gy[int(s * SLOT_DUR * sr):int((s + 1) * SLOT_DUR * sr)]
        if len(seg) < 8192:
            seg = np.pad(seg, (0, 8192 - len(seg)))
        r = librosa.yin(seg, fmin=130.0, fmax=1600.0, sr=sr, frame_length=4096)
        f0 = r[0] if isinstance(r, (tuple, list)) else r
        if len(f0) == 0:
            return None
        m = librosa.hz_to_midi(float(np.median(f0)))
        return m if 50 <= m <= 95 else None

    voxss = {(s, p) for s, dd, p in vox}
    g_notes = notes_from_bp(os.path.join(HERE, "bp_guitar", "guitar_basic_pitch.mid"), 55, 88)
    rhy_keys = {(s, p) for s, dd, p in rhythm}
    lead_keys = {(s, p) for s, dd, p in lead}

    g_rms = librosa.feature.rms(y=gy, frame_length=2048, hop_length=hop)[0]

    def gbar(b):
        a = int(b * SLOTS * SLOT_DUR * sr / hop)
        e = int((b + 1) * SLOTS * SLOT_DUR * sr / hop)
        seg = g_rms[a:e]
        return float(seg.mean()) if len(seg) else 0.0

    # 마디별 기타 55+ 노트
    per_bar = {}
    for s, dd, p in g_notes:
        if any(abs(s - s2) <= 1 and abs(p - p2) <= 2 for s2, p2 in voxss):
            continue
        per_bar.setdefault(s // SLOTS, []).append((s, dd, p))

    cache = {}
    promoted, bars_hit = [], set()
    for b, notes in sorted(per_bar.items()):
        if gbar(b) < 0.02:
            continue
        slots = sorted(set(s for s, dd, p in notes))
        if len(slots) < 4:
            continue
        thr = np.percentile([slot_rms(s) for s in slots], 40)
        kept = []
        for s, dd, p in notes:
            if (s, p) in lead_keys:
                continue
            if s not in cache:
                cache[s] = stem_yin(s)
            m = cache[s]
            ok_pitch = m is not None and abs(m - p) <= 1.5
            ok_energy = slot_rms(s) >= thr
            if ok_energy and (ok_pitch or m is None):
                kept.append((s, dd, p))
        if len(set(s for s, _, _ in kept)) < 4:
            continue
        for s, dd, p in kept:
            promoted.append((s, dd, p))
            bars_hit.add(b)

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
    print(f"v12 승격: {len(promoted)}음 / 마디 {sorted(x+1 for x in bars_hit)}")
    print(f"Lead 총 {len(lead)} / Rhythm 총 {len(rhythm)}")


if __name__ == "__main__":
    main()
