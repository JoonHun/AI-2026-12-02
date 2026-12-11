# -*- coding: utf-8 -*-
"""v2c — Lead 최종 교정:
(a) guitar 화음에서 파워코드 부분집합(root+5도)은 무조건 리듬 유지 (v2b는 저음 없으면 폐기했음)
(b) lead_missing.json(YIN 재확인)은 merge **후** (bar,slot,pitch)로 존재 확인, 없으면 강제 추가
    — 조용히 사라지는 보충음 금지.
"""
import os, json
import numpy as np
import pretty_midi

HERE = os.path.dirname(os.path.abspath(__file__))
STEMS = os.path.join(HERE, "stems", "htdemucs_6s", "gaseum_full")
BPM = 144.23
SLOTS = 16
SLOT_DUR = 60.0 / BPM / 4.0

import importlib.util
spec = importlib.util.spec_from_file_location("v2b", os.path.join(HERE, "transcribe_v2b.py"))
v2b = importlib.util.module_from_spec(spec)
# build 자체는 재사용하지 않고 헬퍼만 쓴다
spec.loader.exec_module.__self__ if False else None
import types
src = open(os.path.join(HERE, "transcribe_v2b.py")).read()
src = src.replace('if __name__ == "__main__":', 'if False:')
v2b = types.ModuleType("v2b")
v2b.__dict__["__file__"] = os.path.join(HERE, "transcribe_v2b.py")
exec(compile(src, "transcribe_v2b.py", "exec"), v2b.__dict__)
notes_from_bp = v2b.notes_from_bp
drum_notes = v2b.drum_notes
merge_sustains = v2b.merge_sustains
is_doublestroke = v2b.is_doublestroke


def chord_is_powercode(ps):
    if len(ps) < 2:
        return False
    for r in set(p % 12 for p in ps):
        if all((p % 12) in (r, (r + 7) % 12) for p in ps):
            return True
    return False


def pc_subset(ps):
    """(r, r+7 mod12) 규칙에 해당하는 부분집합 최대."""
    best = []
    for r in set(p % 12 for p in ps):
        sub = [p for p in ps if p % 12 in (r, (r + 7) % 12)]
        if len(sub) > len(best):
            best = sub
    return best


def split_lead_rhythm(guitar):
    groups = v2b.slot_groups(guitar)
    lead, rhythm, discarded = [], [], []
    for s in sorted(groups):
        ps = groups[s]
        d = max(n[1] for n in guitar if n[0] == s)
        if len(ps) == 1:
            (lead if ps[0] >= 55 else rhythm).append((s, d, ps[0]))
        elif is_doublestroke(ps):
            lead += [(s, d, p) for p in ps]
        else:
            keep = pc_subset(ps)
            if keep:
                rhythm += [(s, d, p) for p in keep]
            else:
                rhythm.append((s, d, min(ps)))
            dropped = [p for p in ps if p not in keep]
            discarded += [(s, p) for p in dropped]
    lead_ss = {s for s, d, p in lead}
    for s, d, p in guitar:
        if 40 <= p < 55 and len(groups.get(s, [])) == 1:
            if any(abs(s - ls) <= 2 for ls in lead_ss):
                lead.append((s, d, p))
    return sorted(set(lead)), sorted(set(rhythm)), sorted(set(discarded))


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

    blended = {}
    for s, d, p in piano + other:
        blended[(s, p)] = max(blended.get((s, p), 0), d)
    blended = [(s, d, p) for (s, p), d in sorted(blended.items())]
    rescued = v2b.rescue_solo_lead(blended, lead)
    print(f"rescued_solo={len(rescued)}")
    lead = sorted(set(lead) | set(rescued))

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

    rhy_low = {(s, p) for s, d, p in rhythm if 40 <= p < 55}
    lead = [(s, d, p) for s, d, p in lead if (s, p) not in rhy_low]

    lead = merge_sustains(lead)
    rhythm = merge_sustains(rhythm)
    bass = merge_sustains(bass)
    vox = merge_sustains(vox)

    # (b) YIN 재확인 결손 — merge 후 실존 확인 후 강제 주입
    gapf = os.path.join(HERE, "lead_missing.json")
    if os.path.exists(gapf):
        voxss = {(s, p) for s, d, p in vox}
        have = {(s, p) for s, d, p in lead}
        added = 0
        for s, d, p in json.load(open(gapf)):
            if (s, p) in have:
                continue
            if any(abs(s - s2) <= 1 and abs(p - p2) <= 2 for s2, p2 in voxss):
                continue
            # 병합된 음표 안에 슬롯이 이미 포함되어 있으면跳过 (slot~slot+d 범위)
            if any(sp == p and s_ <= s < s_ + sd for s_, sd, sp in lead):
                continue
            d_use = min(d, SLOTS)
            # 같은 슬롯의 다른 Lead 음과 충돌하면(16분 단일 비트) 다음 빈 슬롯으로 밀지
            # 않고 이 음표부터 병합 대상이 되지 않게 별도 병합으로 추가
            while any(sp == p and s_ <= s < s_ + sd for s_, sd, sp in lead):
                break
            lead.append((s, d_use, p))
            # 이 음과 슬롯이 겹치는 기존 Lead는 겹침 허용(GP5는 같은 비트 다른 현 OK,
            # fret 배정이 다른 현을 주면 공존 가능) — 왕복 검사는 (slot,midi) 키라 안전
            added += 1
        lead = sorted(set(lead))
        print(f"lead_gap 강제 주입: {added}음")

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
