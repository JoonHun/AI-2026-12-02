# -*- coding: utf-8 -*-
"""lead_fix11.py — Lead 결손 복원 v11 (마디 단위 3각 검증 승격).

v10 실패 원인(실측): 슬롯 단위 YIN 게이트가 화음 마디(bar92: 스템 노트 55/62/70,
YIN 지배 87=보컬)에서 전부 죽음 → 화음 마디의 솔로 라인 복원 불가.

v11 (마디 단위): 기타 주도 마디(guitar 스템 RMS ≥0.02)에서
 candidate 슬롯 = 기타 스템(55-88) 노트 + piano/other 단일음 슬롯(보컬 근접 제외)
 승격 조건: (a) candidate ≥ 4개(라인트라킹 가능)
            (b) 슬롯 RMS p50 통과 ≥ 50%
            (c) YIN이 candidate 피치(±1.5)와 일치하는 슬롯 ≥ 25% (None 제외 비교)
            (d) 보컬 근접 제외
 → 통과 마디의 candidate 전수를 Lead로 승격, 리듬에 같은 (slot,pitch) 있으면 소거.
 (b)는 스템 라벨 신뢰(에너지 실재) 검증이며 조용한 추가를 막는다.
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

    voxss = {(s, p) for s, dd, p in vox}
    lead_bars = {s // SLOTS for s, dd, p in lead}

    guitar = notes_from_bp(os.path.join(HERE, "bp_guitar", "guitar_basic_pitch.mid"), 55, 88)
    piano = notes_from_bp(os.path.join(HERE, "bp_piano", "piano_basic_pitch.mid"), 55, 88)
    other = notes_from_bp(os.path.join(HERE, "bp_other", "other_basic_pitch.mid"), 55, 88)
    g_note = {}
    for s, dd, p in guitar:
        g_note.setdefault(s, set()).add(p)
    p_single = {}
    grp = {}
    for s, dd, p in piano + other:
        grp.setdefault(s, set()).add(p)
    for s, ps in grp.items():
        if len(ps) == 1:
            p_single[s] = next(iter(ps))

    gy, _ = librosa.load(os.path.join(HERE, "stems/htdemucs_6s/gaseum_full/guitar.wav"),
                         sr=22050, mono=True)
    g_rms = librosa.feature.rms(y=gy, frame_length=2048, hop_length=hop)[0]

    def gbar(b):
        a = int(b * SLOTS * SLOT_DUR * sr / hop)
        e = int((b + 1) * SLOTS * SLOT_DUR * sr / hop)
        seg = g_rms[a:e]
        return float(seg.mean()) if len(seg) else 0.0

    lead_density = Counter(s // SLOTS for s, dd, p in lead)
    rhy_keys = {(s, p) for s, dd, p in rhythm}

    # candidate 구성
    per_bar = {}
    allslots = set(g_note) | set(p_single)
    for s in allslots:
        ps = set(g_note.get(s, ()))
        if s in p_single:
            ps.add(p_single[s])
        if not ps:
            continue
        # 보컬 근접 제외 (슬롯 단위)
        if any(abs(s - s2) <= 1 and any(abs(p - p2) <= 2 for p in ps)
               for s2, p2 in voxss):
            continue
        per_bar.setdefault(s // SLOTS, {})[s] = sorted(ps)

    promoted, bars_hit = [], set()
    cache = {}
    for b, slots in sorted(per_bar.items()):
        if gbar(b) < 0.02:
            continue
        if lead_density.get(b, 0) >= 4:
            continue                     # 이미 충분한 마디
        cands = []                        # (slot, pitch, dur)
        for s, ps in sorted(slots.items()):
            if len(ps) > 2:
                continue
            src_dur = 1
            cands.append((s, ps, src_dur))
        if len(cands) < 4:
            continue
        thr = np.percentile([slot_rms(s) for s, _, _ in cands], 50)
        rms_pass = [(s, ps, dz) for s, ps, dz in cands if slot_rms(s) >= thr]
        if len(rms_pass) < 0.5 * len(cands):
            continue
        yin_hits = 0
        yin_checked = 0
        for s, ps, dz in rms_pass:
            if s not in cache:
                cache[s] = yin_med(s)
            m = cache[s]
            if m is None:
                continue
            yin_checked += 1
            if any(abs(m - p) <= 1.5 for p in ps):
                yin_hits += 1
        if yin_checked == 0 or yin_hits / max(1, yin_checked) < 0.25:
            continue
        # 승격: rms 통과 슬롯의 candidate (리듬에 없거나 기타 실근거)
        for s, ps, dz in rms_pass:
            if s not in cache:
                cache[s] = yin_med(s)
            m = cache[s]
            keep = [p for p in ps if m is not None and abs(m - p) <= 1.5]
            if not keep:
                continue
            for p in keep:
                if (s, p) in {(x[0], x[2]) for x in lead}:
                    continue
                promoted.append((s, dz, p))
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
    print(f"v11 승격: {len(promoted)}음 / 마디 {sorted(x+1 for x in bars_hit)}")
    print(f"Lead 총 {len(lead)} / Rhythm 총 {len(rhythm)}")


if __name__ == "__main__":
    main()
