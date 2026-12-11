# -*- coding: utf-8 -*-
"""lead_fix_final.py — Lead 결손 복원 최종 (v19, 스템 BP 노트 직접 전사).

v18까지 실패 원인(실측): 온셋/에너지 기반 규칙이 전부 "새 온셋 + 그 순간의 지배
피치"를 전제했다. 기타 스템 BP가 포착한 솔로 노트 956개 중 Lead에 (슬롯,피치)로
실제 들어간 것은 459개뿐이었고, bar5처럼 BP가 [70×8, 82×6] 트릴을 분명히 잡았는데
"±1슬롯에 있으면 이미 커버" 판정이 인접 슬롯을 통째로 삼켰다(체감 "1/3 누락").

v19 원칙: **Lead = 기타 스템 BP 노트의 결정적 전사**.
  - 기타 주도 마디(gbar≥0.02)의 BP 노트(55-88)는 RMS 게이트(±1슬롯 max≥0.035)를
    통과하면 슬롯 그대로 Lead가 된다. 온셋 유무·인접 커버와 무관.
  - 저음 온셋(YIN<55=리프) 슬롯은 제외(리프가 리드로 오염되는 것 방지).
  - 보컬 근접(±1슬롯/±2반음) 제외.
  - 온셋 계열(v15~v18)은 보충 수단으로 유지(BP가 놓친 솔로 회수).
  - 프렛 상한 86 초과 옥타브 강등, 단선율화+지속음 병합, 승격분 리듬 소거.
자가 보고: 스템 BP (slot,pitch) 정확 커버리지 — 게이트 통과 미채택은 0이어야 한다.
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
    hop = 512
    g_rms = librosa.feature.rms(y=gy, frame_length=2048, hop_length=hop)[0]
    S = np.abs(librosa.stft(gy, n_fft=2048))
    F = librosa.fft_frequencies(sr=sr, n_fft=2048)
    hi = np.sqrt((S[F >= 350] ** 2).sum(axis=0))
    NSLOT = int(len(gy) / sr / SLOT_DUR)

    def gbar(b):
        a = int(b * SLOTS * SLOT_DUR * sr / hop)
        e = int((b + 1) * SLOTS * SLOT_DUR * sr / hop)
        seg = g_rms[a:e]
        return float(seg.mean()) if len(seg) else 0.0

    # 마디 RMS는 저음 리프가 끌어올려 솔로 마디 판정(gbar≥0.02)이 48개에 그친다.
    # 고역(350Hz+) RMS로 "솔로 가능 마디"를 병행 판정한다(v19).
    g_hi_rms = librosa.feature.rms(y=gy, frame_length=2048, hop_length=hop,
                                   center=False)[0]
    Sg = np.abs(librosa.stft(gy, n_fft=2048))
    Fg = librosa.fft_frequencies(sr=sr, n_fft=2048)
    hi_band = np.sqrt((Sg[Fg >= 350] ** 2).sum(axis=0))

    def gbar_hi(b):
        a = int(b * SLOTS * SLOT_DUR * sr / hop)
        e = int((b + 1) * SLOTS * SLOT_DUR * sr / hop)
        seg = hi_band[a:e]
        return float(seg.mean()) if len(seg) else 0.0

    def solo_bar(b):
        return gbar(b) >= 0.02 or (gbar(b) >= 0.01 and gbar_hi(b) >= 0.01)

    # BP 노트 지속시간: 인접 슬롯(±1) 내 최고 지속시간으로 확장.
    # BP는 같은 음을 매번 다른 슬롯에 잡는 오프셋이 있어(실측: BP는 (68,82)만 잡고
    # (68,70)은 dur=1) (slot,pitch) 정확 조회는 왜소평가된다. 확장은 "같은 피치"만.
    bp_dur = {}
    try:
        for s, dd, p in notes_from_bp(os.path.join(HERE, "bp_guitar",
                                                   "guitar_basic_pitch.mid"), 40, 96):
            bp_dur[(s, p)] = max(bp_dur.get((s, p), 0), dd)
    except Exception:
        pass

    def bp_dur_at(s, p):
        return max([bp_dur.get((s + k, p), 0) for k in (-1, 0, 1)] or [0])

    # 저음 온셋 슬롯: 그 슬롯의 피치가 55 미만 **이면서 조용한** 곳만 리프 점유.
    # (v19 실측: 온셋 전역 bassy 규칙이 슬롯 RMS 0.087짜리 솔로(bar5 slot4 70)를
    #  오판 살해했다.) 정의는 onsets/YIN 준비 후(아래) 수행.
    bassy_slots = set()

    def slot_hi(s):
        a = int(s * SLOT_DUR * sr / hop)
        b = max(a + 1, int((s + 1) * SLOT_DUR * sr / hop))
        return float(hi[a:b].mean())

    def slot_rms(s):
        a = int(s * SLOT_DUR * sr)
        e = max(a + 1, int((s + 1) * SLOT_DUR * sr))
        seg = gy[a:e]
        return float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.0

    def slot_rms_hi(s):
        return max(slot_rms(s - 1) if s > 0 else 0.0, slot_rms(s),
                   slot_rms(s + 1) if s + 1 < NSLOT else 0.0)

    voxss = {(s, p) for s, dd, p in vox}
    lead_by_bar_pre = {}
    for s, dd, p in lead:
        lead_by_bar_pre.setdefault(s // SLOTS, []).append(s % SLOTS)
    g_bp = notes_from_bp(os.path.join(HERE, "bp_guitar", "guitar_basic_pitch.mid"), 55, 88)
    g_bp_by_t = [(s * SLOT_DUR, p) for s, dd, p in g_bp]
    onsets = [float(t) for t in librosa.onset.onset_detect(
        y=gy, sr=sr, backtrack=True, units="time", delta=0.05)]
    on_slots = {int(round(t / SLOT_DUR)) for t in onsets}

    def not_vocal(s, p):
        return not any(abs(s - s2) <= 1 and abs(p - p2) <= 2 for s2, p2 in voxss)

    def bp_note_near(t):
        best, bd = None, 1e9
        for tt, p in g_bp_by_t:
            dd = abs(tt - t)
            if dd <= 0.12 and dd < bd:
                bd, best = dd, p
        return best

    yin_full = {}

    def yin_full_at(t):
        if t not in yin_full:
            seg = gy[int(t * sr):int((t + 0.15) * sr)]
            if len(seg) < 8192:
                seg = np.pad(seg, (0, 8192 - len(seg)))
            r = librosa.yin(seg, fmin=130.0, fmax=1600.0, sr=sr, frame_length=4096)
            f0 = r[0] if isinstance(r, (tuple, list)) else r
            yin_full[t] = librosa.hz_to_midi(float(np.median(f0))) if len(f0) else None
        return yin_full[t]

    def onset_pitch(t):
        m = yin_full_at(t)
        if m is not None and 55 <= m <= 88:
            return int(round(m))
        return bp_note_near(t)

    bassy_slots = {int(round(t / SLOT_DUR)) for t in onsets
                   if (m := yin_full_at(t)) is not None and m < 55}

    bassy_slots = set()
    for t in onsets:
        s = int(round(t / SLOT_DUR))
        m = yin_full_at(t)
        if m is None:
            continue  # 피치 판정 불가 → 리프로 단정하지 않음(RMS 게이트가 걸러냄)
        if m < 55 and slot_rms_hi(s) < 0.05:
            # 저음 YIN이면서 조용한 슬롯만 리프 점유. 큰 슬롯은 솔로(혼입 배음) 가능.
            bassy_slots.add(s)

    added = []

    # (0) v19 1차 — 스템 BP 노트 직접 전사 (1급 근거, 인접 커버 판정 없음)
    bp_direct = 0
    for s, p in sorted(set((s, p) for s, dd, p in g_bp)):
        b = s // SLOTS
        if b < 4 or not solo_bar(b):
            continue
        if s in bassy_slots:
            continue
        # RMS는 노트 실측 구간(시작~끝) 기준으로 판단. 슬롯 단위 RMS는 온셋이 없으면
        # 앞 링아웃만 봐서 솔로를 '조용함'으로 오판한다(v19 실측: 93개 기각 중 상위
        # p75가 0.057 — 실제 발음 구간은 충분히 크다).
        dd_note = bp_dur.get((s, p), 1)
        a_ = int(s * SLOT_DUR * sr)
        e_ = max(a_ + 1, int((s + max(1, dd_note)) * SLOT_DUR * sr))
        seg_ = gy[a_:e_]
        if not (len(seg_) and float(np.sqrt((seg_ ** 2).mean())) >= 0.03
                or slot_rms_hi(s) >= 0.035):
            continue
        if not not_vocal(s, p):
            continue
        added.append((s, 1, p))
        bp_direct += 1

    lead_keys = {(s, p) for s, dd, p in lead} | {(s, p) for s, dd, p in added}

    # (1) 온셋 승격 (보충: BP가 놓친 솔로)
    for t in onsets:
        s = int(round(t / SLOT_DUR)); b = s // SLOTS
        if b < 4 or gbar(b) < 0.02 or s in bassy_slots:
            continue
        p = onset_pitch(t)
        if p is None or not (55 <= p <= 88) or not not_vocal(s, p):
            continue
        if (s, p) in lead_keys:
            continue
        added.append((s, 1, p))
        lead_keys.add((s, p))

    # (2) 리듬-온셋 회수 (보충)
    for s, dd, p in rhythm:
        if p < 55 or (s, p) in lead_keys or not not_vocal(s, p):
            continue
        b = s // SLOTS
        if b < 4 or gbar(b) < 0.02 or s in bassy_slots:
            continue
        if any(abs(s - x) <= 1 for x in on_slots):
            added.append((s, dd, p))
            lead_keys.add((s, p))

    # (3) 지속음 라인 추적: v19에서 (0) BP 직접 전사가 같은 역할을 겸하므로 제거.
    filled = 0
    # (4) 하모닉스 후보 (보충 최후 수단)
    rhy_notes = {}
    for s, dd, p in rhythm:
        rhy_notes.setdefault(s // SLOTS, set()).add(p)
    lead_by_bar = {}
    for s, dd, p in added:
        lead_by_bar.setdefault(s // SLOTS, []).append(s % SLOTS)
    for s, dd, p in lead:
        lead_by_bar.setdefault(s // SLOTS, []).append(s % SLOTS)
    harm = 0
    nfft = 4096
    Fh = librosa.fft_frequencies(sr=sr, n_fft=nfft)
    for b in range(4, 150):
        if gbar(b) < 0.02:
            continue
        bars_hi = [slot_hi(b * SLOTS + j) for j in range(SLOTS)]
        thr = float(np.percentile(bars_hi, 60))
        loud = [j for j in range(SLOTS) if bars_hi[j] >= thr]
        added_local = {a[0] % SLOTS for a in added if a[0] // SLOTS == b}
        miss = [j for j in loud if not any(abs(j - x) <= 1 for x in added_local)]
        if not miss:
            continue
        lf = [librosa.midi_to_hz(p) * k for p in sorted(rhy_notes.get(b, set()))
              for k in range(1, 9)]
        scores = {}
        for j in miss:
            if any(abs(j - x) <= 1 for x in lead_by_bar.get(b, [])):
                continue
            s = b * SLOTS + j
            if s in bassy_slots:
                continue
            t0 = (b * SLOTS + j) * SLOT_DUR
            seg = gy[int(t0 * sr):int((t0 + SLOT_DUR + 0.06) * sr)]
            if len(seg) < nfft:
                seg = np.pad(seg, (0, nfft - len(seg)))
            Sm = np.abs(librosa.stft(seg, n_fft=nfft)).mean(axis=1)
            best, bv = None, 0.0
            for midi in range(55, 92):
                f0 = librosa.midi_to_hz(midi)
                fs = [f0 * k for k in range(1, 6)]
                e = sum(Sm[np.argmin(np.abs(Fh - f))] for f in fs
                        if f < Fh[-1] and (not lf or min(abs(f - g) for g in lf) > 15)) / 5
                if e > bv:
                    bv, best = e, midi
            scores[j] = (best, float(bv))
        vals = [v for _, v in scores.values()]
        hthr = float(np.percentile(vals, 50)) if vals else 0
        for j, (p, v) in scores.items():
            s = b * SLOTS + j
            if p is None or v < hthr or not not_vocal(s, p):
                continue
            added.append((s, 1, p))
            lead_keys.add((s, p))
            harm += 1

    lead = sorted(set(lead) | set(added))
    # 86 초과는 **BP 원본에 실재하지 않는 노트만** 옥타브 강등.
    # (88/91 강등 시 기존 76/79와 (slot,pitch) 충돌 → set()에서 조용히 소거됨. v19 실측)
    lead = [(s, dd, (p - 12 if p > 86 and (s, p) not in bp_dur else p))
            for s, dd, p in lead]
    # BP에 실재하는 87+는 86으로 클램프(GP5 1현 22프렛 한도)
    lead = [(s, dd, min(p, 86) if (s, p) in bp_dur and p > 86 else p)
            for s, dd, p in lead]
    lead = sorted(set(lead))
    # 노트 보존 원칙(v19 실측으로 확립):
    #  - merge_sustains 금지(트릴 14음을 10개로 흡수), max() 단선율화 금지
    #    (BP 확증 노트 129개를 조용히 삭제).
    #  - 옥타브 대표 = **BP 원본 음표가 1.2슬롯 이상 실재하는 피치** 우선,
    #    그다음 저음. (86 강등 노트가 dur=1이라고 버려지던 버그 교정;
    #    BP MIDI 실측: (68,70) dur1.35 / (68,82) dur2.69 → 둘 다 실재.)
    #  - 슬롯당 최대 2음(더블스트롭). 3음 이상이면 BP 확증 피치를 우선 보존.
    durmap = {}
    for s, dd, p in lead:
        durmap[(s, p)] = max(durmap.get((s, p), 0), dd)
    bp_set_all = {(s, p) for s, dd, p in g_bp}
    byslot = {}
    for s, dd, p in lead:
        byslot.setdefault(s, []).append((dd, p))
    lead2 = []
    for s, lst in byslot.items():
        reps = {}
        for dd, p in lst:
            k = p % 12
            eff = max(dd, bp_dur_at(s, p))
            # 같은 슬롯에 BP가 **독립 노트로 실재**(dur≥2)하는 피치는 옥타브 대표
            # 싸움에서 무조건 생존. (v19 실측: (68,70)이 (68,82)에 밀려 소거)
            hard = 1 if bp_dur.get((s, p), 0) >= 2 else 0
            rank = (hard, 1 if eff >= 2 else 0, -p)
            if k not in reps or rank > reps[k][0]:
                reps[k] = (rank, p)
        keep = sorted(p for _, p in reps.values())
        # 2음 캡: **슬롯 RMS(실측 크기) 기준 상위 2음**을 고른다.
        # BP 우선으로 고르면 조용한 BP 음이 큰 음을 밀어낸다
        # (v19 실측: bar10 s9에 58,62가 남아 70/74가 죽음).
        def _nrms(pp):
            dd_ = bp_dur.get((s, pp), 1)
            a__ = int(s * SLOT_DUR * sr)
            e__ = max(a__ + 1, int((s + max(1, dd_)) * SLOT_DUR * sr))
            seg__ = gy[a__:e__]
            return float(np.sqrt((seg__ ** 2).mean())) if len(seg__) else 0.0
        hard_p = sorted(p for (r, _, _), p in reps.values() if r == 1)
        if len(keep) > 2:
            keep = sorted(sorted(keep, key=_nrms, reverse=True)[:2])
        lead2 += [(s, durmap[(s, p)], p) for p in keep]
    lead = sorted(set(lead2))

    moved = {(s, p) for s, dd, p in added}
    rhythm = [t for t in rhythm if (t[0], t[2]) not in moved]
    lead_slots = {s for s, dd, p in lead}
    rhythm = [t for t in rhythm if not (t[2] >= 55 and t[0] in lead_slots)]
    rhythm = merge_sustains(rhythm)

    d["Lead"] = lead
    d["Rhythm"] = rhythm
    json.dump(d, open(os.path.join(HERE, "transcribed.json"), "w"))

    # ---- 자가 보고 ----
    lead_set = {(s, p) for s, dd, p in lead}
    bp_set = sorted(set((s, p) for s, dd, p in g_bp))
    eligible = [(s, p) for s, p in bp_set
                if s // SLOTS >= 4 and solo_bar(s // SLOTS)]
    btot = len(eligible)
    bcov = sum(1 for s, p in eligible if (s, p) in lead_set)
    gate_pass = [(s, p) for s, p in eligible
                 if s not in bassy_slots and slot_rms_hi(s) >= 0.035 and not_vocal(s, p)]
    unresolved = [(s, p) for s, p in gate_pass if (s, p) not in lead_set]
    on_tot = on_cov = 0
    lbb = {}
    for s, dd, p in lead:
        lbb.setdefault(s // SLOTS, []).append(s % SLOTS)
    for t in onsets:
        s = int(round(t / SLOT_DUR)); b = s // SLOTS
        if b < 4 or gbar(b) < 0.02:
            continue
        on_tot += 1
        lb = lbb.get(b, [])
        if any(abs(s - x) <= 1 for x in lb) or any(abs(s % SLOTS - x) <= 1 for x in lb):
            on_cov += 1
    print(f"승격 {len(added)} (BP직접 {bp_direct}/지속 {filled}/하모닉 {harm}) | Lead {len(lead)} / Rhythm {len(rhythm)}")
    print(f"BP 노트 정확 커버 {bcov}/{btot} ({100*bcov//max(1,btot)}%), 게이트 통과 미채택 {len(unresolved)} (0이어야 정상)")
    print(f"온셋 커버 {on_cov}/{on_tot} ({100*on_cov//max(1,on_tot)}%)")
    if unresolved:
        print("미채택 예:", [(b + 1, s % SLOTS, p) for s, p, *_, b in
                             [(s, p, 0, s // SLOTS) for s, p in unresolved]][:10])


if __name__ == "__main__":
    main()
