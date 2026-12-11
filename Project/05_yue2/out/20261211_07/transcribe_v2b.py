# -*- coding: utf-8 -*-
"""v2b — 누락 교정:
(a) 리듬 기타 파워코드는 root+5도만 유지 (그 외 3도/7도/9도 음은 다른 스템 노트로 판단해 폐기)
    — 데믹스 기타 스템에 섞인 보컬/piano 음(62+)이 Lead로 새는 것을 차단.
(b) Lead는 기타 음역(40~86) 중 단선율만. (v2에서 guitar 62+가 Lead로 다수 유입된 것 교정)
(c) 리듬 리프(40~54)와 3슬롯 이상 겹치는 Lead 음은 제외(리프를 리드가 복창하는 것 방지).
(d) lead_gap.py의 YIN 재확인 음을 최종 보충(merge 전).
"""
import os, json
import numpy as np
import soundfile as sf
import pretty_midi

HERE = os.path.dirname(os.path.abspath(__file__))
STEMS = os.path.join(HERE, "stems", "htdemucs_6s", "gaseum_full")
BPM = 144.23
SLOTS = 16
SLOT_DUR = 60.0 / BPM / 4.0


def notes_from_bp(path, lo, hi):
    pm = pretty_midi.PrettyMIDI(path)
    out = {}
    for inst in pm.instruments:
        for n in inst.notes:
            if not (lo <= n.pitch <= hi):
                continue
            s = max(0, int(round(n.start / SLOT_DUR)))
            e = int(round(n.end / SLOT_DUR))
            d = max(1, min(e - s, SLOTS))
            k = (s, int(n.pitch))
            if k not in out or d > out[k][1]:
                out[k] = (s, d, int(n.pitch))
    return sorted(out.values())


def slot_groups(notes):
    g = {}
    for s, d, p in notes:
        g.setdefault(s, []).append(p)
    return {s: sorted(set(v)) for s, v in g.items()}


def is_doublestroke(ps):
    return len(ps) == 2 and min(ps) >= 57 and 9 <= (max(ps) - min(ps)) <= 19


def chord_is_powercode(ps):
    """전체 음집합이 root+5도 구조인가(옥타브 중복 허용): 모든 음이 r 또는 r+7 (mod 12)."""
    if len(ps) < 2:
        return False
    roots = set(p % 12 for p in ps)
    for r in roots:
        if all((p % 12) in (r, (r + 7) % 12) for p in ps):
            return True
    return False


def split_lead_rhythm(guitar):
    """리듬=파워코드(그 외 화음음 폐기+로그), 리드=단음(단선율)+더블스트롭."""
    groups = slot_groups(guitar)
    lead, rhythm, discarded = [], [], []
    for s in sorted(groups):
        ps = groups[s]
        d = max(n[1] for n in guitar if n[0] == s)
        if len(ps) == 1:
            (lead if ps[0] >= 55 else rhythm).append((s, d, ps[0]))
        elif is_doublestroke(ps):
            lead += [(s, d, p) for p in ps]
        elif chord_is_powercode(ps):
            rhythm += [(s, d, p) for p in ps]
        else:
            # 파워코드 아니면: root+5도 부분집합만 리듬, 나머지는 타 스템 노트로 폐기
            keep = [p for p in ps if p <= 54]
            if keep and chord_is_powercode(keep):
                rhythm += [(s, d, p) for p in keep]
            dropped = [p for p in ps if p not in keep]
            discarded += [(s, p) for p in dropped]
            # 화음 슬롯인데 저음만 남고 고음이 다 폐기되면 그 음은 리듬 루트만 유지
            if not keep and ps:
                rhythm.append((s, d, min(ps)))
                discarded = discarded[:-0] if discarded else discarded
    # 저음 린크
    lead_ss = {s for s, d, p in lead}
    for s, d, p in guitar:
        if 40 <= p < 55 and len(groups.get(s, [])) == 1:
            if any(abs(s - ls) <= 2 for ls in lead_ss):
                lead.append((s, d, p))
    return sorted(set(lead)), sorted(set(rhythm)), sorted(set(discarded))


def merge_sustains(notes, cap=SLOTS):
    byp = {}
    for s, d, p in notes:
        byp.setdefault(p, []).append((s, d))
    out = []
    for p, ls in byp.items():
        ls.sort()
        cs, cd = ls[0]
        for s, d in ls[1:]:
            if s <= cs + cd:
                cd = max(cd, s + d - cs)
            else:
                out.append((cs, min(cd, cap), p)); cs, cd = s, d
        out.append((cs, min(cd, cap), p))
    return sorted(out)


def rescue_solo_lead(piano_other, lead):
    """Lead가 없는 마디에서 piano+other의 3연속+ 단선율(55~90) 라인을 Lead로 이관.
    (v2의 >=62 3음 규칙은 보컬 82류 혼입 원인 — 연속성(3+온셋) 게이트로 조임)"""
    lead_bars = {s // 16 for s, d, p in lead}
    groups = slot_groups(piano_other)
    per_bar = {}
    for s, ps in groups.items():
        if len(ps) == 1 and 55 <= ps[0] <= 90:
            per_bar.setdefault(s // 16, []).append((s, ps[0]))
    rescued = []
    for b, ns in per_bar.items():
        if b in lead_bars and len(ns) < 5:
            continue
        if b not in lead_bars and len(ns) < 3:
            continue
        ss = sorted(s for s, p in ns)
        # 연속성: 온셋 간격 8슬롯 이내로 이어지는 사슬이 3+개
        chain = 1
        best = 1
        for a, c in zip(ss, ss[1:]):
            chain = chain + 1 if c - a <= 8 else 1
            best = max(best, chain)
        if best >= 3:
            d_map = {}
            for s, d, p in piano_other:
                d_map[(s, p)] = max(d_map.get((s, p), 0), d)
            rescued += [(s, d_map.get((s, p), 1), p) for s, p in ns]
    return rescued


def drum_notes(wav_path):
    import librosa
    y, sr = librosa.load(wav_path, sr=22050, mono=True)
    onsets = librosa.onset.onset_detect(y=y, sr=sr, backtrack=True, units="time",
                                        delta=0.07)
    S = np.abs(librosa.stft(y, n_fft=2048))
    F = librosa.fft_frequencies(sr=sr, n_fft=2048)
    low = np.sqrt((S[F < 180] ** 2).sum(axis=0))
    mid = np.sqrt((S[(F >= 180) & (F < 6000)] ** 2).sum(axis=0))
    hi_ = np.sqrt((S[F >= 6000] ** 2).sum(axis=0))
    hop = 512
    out = set()
    for t in onsets:
        s = int(round(t / SLOT_DUR))
        f = min(int(t * sr / hop), len(low) - 1)
        l, m, h = low[f], mid[f], hi_[f]
        tot = l + m + h + 1e-9
        if l / tot > 0.62:
            kits = [36]
        elif h / tot > 0.55:
            kits = [42]
        elif m / tot > 0.45:
            kits = [38]
        else:
            kits = [49]
        if l / tot > 0.35 and h / tot > 0.30 and 36 not in kits and 42 not in kits:
            kits = [36, 42]
        for kit in kits:
            out.add((s, kit))
    return sorted((s, 1, kit) for (s, kit) in out)


def build():
    guitar = notes_from_bp(os.path.join(HERE, "bp_guitar", "guitar_basic_pitch.mid"), 40, 86)
    piano = notes_from_bp(os.path.join(HERE, "bp_piano", "piano_basic_pitch.mid"), 40, 90)
    other_midi = os.path.join(HERE, "bp_other", "other_basic_pitch.mid")
    other = notes_from_bp(other_midi, 40, 90) if os.path.exists(other_midi) else []
    bass = notes_from_bp(os.path.join(HERE, "bp_bass", "bass_basic_pitch.mid"), 28, 55)
    vox = notes_from_bp(os.path.join(HERE, "bp_vocals", "vocals_basic_pitch.mid"), 55, 80)
    drums = drum_notes(os.path.join(STEMS, "drums.wav"))

    lead, rhythm, discarded = split_lead_rhythm(guitar)
    print(f"lead={len(lead)} rhythm={len(rhythm)} discarded_from_chords={len(discarded)}")
    print("  폐기 샘플:", discarded[:12])

    blended = {}
    for s, d, p in piano + other:
        blended[(s, p)] = max(blended.get((s, p), 0), d)
    blended = [(s, d, p) for (s, p), d in sorted(blended.items())]
    rescued = rescue_solo_lead(blended, lead)
    print(f"rescued_solo={len(rescued)}")
    lead = sorted(set(lead) | set(rescued))

    # 단선율 정리: 같은 슬롯은 더블스트롭만 허용, 아니면 최고음만
    byslot = {}
    for s, d, p in lead:
        byslot.setdefault(s, []).append((d, p))
    lead2 = []
    for s, lst in byslot.items():
        ps = sorted(p for _, p in lst)
        keep = ps if is_doublestroke(ps) else [max(ps)]
        dd = max(d for d, p in lst if p in keep)
        lead2 += [(s, dd, p) for p in keep]
    lead = sorted(set(lead2))

    # 리듬 리프 복창 제거: 리듬(40~54)과 겹치는 Lead 저음 제외
    rhy_low = {(s, p) for s, d, p in rhythm if 40 <= p < 55}
    lead = [(s, d, p) for s, d, p in lead if (s, p) not in rhy_low]

    # YIN 재확인 보충 (lead_gap.py 산출)
    gapf = os.path.join(HERE, "lead_missing.json")
    if os.path.exists(gapf):
        voxss = {(s, p) for s, d, p in vox}
        leadss = {(s, p) for s, d, p in lead}
        add = []
        for s, d, p in json.load(open(gapf)):
            if (s, p) in leadss or (s, p) in voxss:
                continue
            if any(abs(s - s2) <= 1 and abs(p - p2) <= 2 for s2, p2 in voxss):
                continue
            add.append((s, d, p))
        lead = sorted(set(lead) | set(add))
        print(f"lead_gap(YIN확정) 보충: {len(add)}음")

    lead = merge_sustains(lead)
    rhythm = merge_sustains(rhythm)
    bass = merge_sustains(bass)
    vox = merge_sustains(vox)

    last = max(n[0] for n in guitar + bass + vox + drums + lead + rhythm)
    NBAR = (last // SLOTS) + 1
    dur = NBAR * SLOTS * SLOT_DUR
    print(f"NBAR={NBAR} dur={dur:.1f}s")
    assert 240 <= dur < 300, (NBAR, dur)

    parts = []
    for name, notes in [("Lead", lead), ("Rhythm", rhythm), ("Bass", bass),
                        ("Drums", drums), ("Vocal", vox)]:
        notes = [(s, dd, p) for s, dd, p in notes if 0 <= s < NBAR * SLOTS]
        parts.append({"name": name, "snapped": notes})
        print(f"[{name}] snapped={len(notes)}")
    return parts


if __name__ == "__main__":
    parts = build()
    json.dump({p["name"]: p["snapped"] for p in parts},
              open(os.path.join(HERE, "transcribed.json"), "w"))
    print("WROTE transcribed.json")
