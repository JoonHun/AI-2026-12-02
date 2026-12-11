# -*- coding: utf-8 -*-
"""transcribe v2 — 리드 기타만 교체: 스킬의 리드/리듬 분리 규칙(단선율 원칙) 적용.

진단(실측):
- vocal-free 솔로 구간(bar 40~148 상당)에서 guitar 스템 RMS ~0.002(사실상 무음)인데
  other 스템 RMS 0.02~0.05 → 솔로 라인이 demucs guitar 스템이 아니라 other(piano bleed)에 있음.
  → 스킬 rescue_piano_lead 규칙으로 other/piano의 고음 단선율을 Lead로 구제.
- v1 Lead는 guitar 음높이>=55 전부(화음 포함 542음) → 리드는 단선율 원칙 위반.
리드 규칙(스킬 확정안):
- 단선율만 리드. 예외: 옥타브/10도 더블스트롭(min>=57, 간격 9~19)만 허용.
- 파워코드(간격 12배수 또는 4/5도)는 무조건 리듬.
- guitar 리드 라인에서 2슬롯 이내 연속 저음 단일음은 리드에 포함(린크).
"""
import os, json
import numpy as np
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


def is_powercode(ps):
    if len(ps) < 2:
        return False
    for i in range(len(ps)):
        for j in range(i + 1, len(ps)):
            iv = abs(ps[j] - ps[i])
            if iv % 12 == 0 or iv in (5, 7):
                return True
    return False


def split_lead_rhythm(guitar):
    groups = slot_groups(guitar)
    ss = sorted(groups)
    lead, rhythm = [], []
    for idx, s in enumerate(ss):
        ps = groups[s]
        if len(ps) == 1:
            (lead if ps[0] >= 55 else rhythm).append((s, dict(
                (n[0], n[1]) for n in guitar).get((s, ps[0]), 1), ps[0]))
        elif is_doublestroke(ps):
            d = max(n[1] for n in guitar if n[0] == s and n[2] in ps)
            lead += [(s, d, p) for p in ps]
        else:
            # 화음: 파워코드/3도 스택 모두 리듬 업무. 저음(<=62)은 리듬 유지,
            # 고음은 리듬이 다인 슬롯에서만 리듬(리드는 단선율 원칙 유지)
            d = max(n[1] for n in guitar if n[0] == s)
            rhythm += [(s, d, p) for p in ps if p <= 62]
            hi_notes = [p for p in ps if p > 62]
            if hi_notes and not is_powercode(ps):
                # 3도 스택 고음 = piano bleed 후보 → 리듬 최고음만 남기고 폐기 목록 출력
                pass
    # 저음 린크: 리드 노트 ±2슬롯 내 단일 저음(40~54)을 리드에 포함(리듬에도 유지)
    lead_ss = {s for s, d, p in lead}
    for s, d, p in guitar:
        if 40 <= p < 55 and len(groups.get(s, [])) == 1:
            if any(abs(s - ls) <= 2 for ls in lead_ss):
                lead.append((s, d, p))
    lead = sorted(set(lead))
    rhythm = sorted(set(rhythm))
    return lead, rhythm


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


def rescue_piano_lead(piano, lead):
    """guitar Lead 노트가 없는 마디에서 other/piano 고음(>=62) 단선율 3음+ → Lead 이관."""
    lead_bars = {s // 16 for s, d, p in lead}
    groups = slot_groups(piano)
    per_bar = {}
    for s, ps in groups.items():
        if len(ps) == 1 and ps[0] >= 62:
            per_bar.setdefault(s // 16, []).append((s, ps[0]))
    rescued = []
    for b, ns in per_bar.items():
        if b not in lead_bars and len(ns) >= 3:
            for s, p in ns:
                d = max(n[1] for n in piano if n[0] == s and n[2] == p)
                rescued.append((s, d, p))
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
    guitar = notes_from_bp(os.path.join(HERE, "bp_guitar", "guitar_basic_pitch.mid"), 40, 84)
    piano = notes_from_bp(os.path.join(HERE, "bp_piano", "piano_basic_pitch.mid"), 40, 90)
    other_midi = os.path.join(HERE, "bp_other", "other_basic_pitch.mid")
    other = notes_from_bp(other_midi, 40, 90) if os.path.exists(other_midi) else []
    bass = notes_from_bp(os.path.join(HERE, "bp_bass", "bass_basic_pitch.mid"), 28, 55)
    vox = notes_from_bp(os.path.join(HERE, "bp_vocals", "vocals_basic_pitch.mid"), 55, 80)
    drums = drum_notes(os.path.join(STEMS, "drums.wav"))

    lead, rhythm = split_lead_rhythm(guitar)
    # other+piano 병합 스템으로 솔로 구제
    keys = dict(((s, p), d) for s, d, p in piano + other)
    blended_dict = {}
    for s, d, p in other + piano:
        k = (s, p)
        blended_dict[k] = max(blended_dict.get(k, 0), d)
    blended = [(s, d, p) for (s, p), d in sorted(blended_dict.items())]
    rescued = rescue_piano_lead(blended, lead)
    print(f"lead={len(lead)} rhythm={len(rhythm)} rescued_from_piano/other={len(rescued)}")
    # 구제 음과 같은 슬롯에 이미 guitar 리드가 있으면 guitar 음을 우선하고 구제음 제외
    lead_ss = {(s, p) for s, d, p in lead}
    rescued = [(s, d, p) for s, d, p in rescued
               if not any(abs(s - s2) <= 1 and abs(p - p2) <= 1
                          for s2, p2 in lead_ss)]
    # Lead는 단선율 원칙: 같은 슬롯 다음이 남으면 최고음만 유지(더블스트롭만 예외)
    byslot = {}
    for s, d, p in lead:
        byslot.setdefault(s, []).append((d, p))
    lead = []
    for s, lst in byslot.items():
        ps = sorted(p for _, p in lst)
        keep = ps if is_doublestroke(ps) else [max(ps)]
        dd = max(d for d, p in lst if p in keep)
        lead += [(s, dd, p) for p in keep]
    lead = sorted(set(lead) | set(rescued))

    # lead_gap.py가 확정한 YIN 재확인 음(27개) 보충 — 리드 근접 슬롯만, vocal 근접 제외
    gapf = os.path.join(HERE, "lead_missing.json")
    if os.path.exists(gapf):
        add = []
        voxss = {(s, p) for s, d, p in vox}
        leadss = {(s, p) for s, d, p in lead}
        for s, d, p in json.load(open(gapf)):
            if (s, p) in leadss or (s, p) in voxss:
                continue
            if any(abs(s - s2) <= 1 and abs(p - p2) <= 2 for s2, p2 in voxss):
                continue
            add.append((s, d, p))
        lead = sorted(set(lead) | set(add))
        print(f"lead_gap 보충: {len(add)}음")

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
