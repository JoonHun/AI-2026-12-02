# -*- coding: utf-8 -*-
"""ACE-Step 실음원(gaseum_full.wav) → 4트랙 GP5 전사 (리듬기타/베이스/드럼/보컬).

원칙(스킬 audio-to-score-pipeline): 리듬·코드·멜로디를 LLM이 만들지 않는다.
전부 실측 데이터의 결정적 변환:
- 템포: librosa beat_track IBI 중앙값 실측 → 144.23 BPM (16분 = 0.104초)
- 스템: demucs htdemucs_6s (guitar/bass/drums/piano/vocals)
- 피치: basic-pitch(ONNX) MIDI (틱 그리드 120bpm 고정, div=220 — --midi-tempo 무시)
- 드럼: drums 스템 온셋 피크 + low/high 대역 판정 → 36 킥 / 38 스네어 / 42 hats
- 스냅: slot = round(t / slot_dur), slot_dur = 60/BPM/4 — 계수는 grid와 무관한 시간 기준
- 지속음 병합(드럼 제외, 상한 16슬롯), 프렛 0..22, string1=하이E [64,59,55,50,45,40]
- GP5: note.value==fret(비드럼), 드럼 value==킷 번호, SLOT_T=120틱 16분 단일 길도,
  MeasureHeader.start=(i+1)*16*SLOT_T, tripletFeel=none, 마커 없음, Bass ottavaBassa(Beat)
"""
import os, sys, json
import numpy as np
import soundfile as sf
import pretty_midi

HERE = os.path.dirname(os.path.abspath(__file__))
STEMS = os.path.join(HERE, "stems", "htdemucs_6s", "gaseum_full")
BP = os.path.join(HERE)
BPM = 144.23          # librosa IBI median 실측 (p10 0.405 / p90 0.427 — 단일 격자)
SLOTS = 16
NBAR = None           # 아래에서 길이로 계산
SLOT_T = 120          # GP5 16분 틱 (fromTime(120)->value 16 검증됨)
STD6 = [64, 59, 55, 50, 45, 40]
BASS4 = [43, 38, 33, 28, 0, 0]
KIT = {36: 6, 35: 6, 38: 5, 40: 5, 42: 4, 44: 4, 46: 2, 49: 3, 51: 1, 53: 1, 48: 3, 47: 2, 45: 1}
SLOT_DUR = 60.0 / BPM / 4.0   # 초/슬롯 (basic-pitch 그리드와 무관한 물리 시간)


def snapped_from_bp(path, lo, hi, dedup_dur=True):
    """basic-pitch MIDI -> [(slot, dur_slots, pitch)] 스냅, 음역 필터, 동시타 dedup."""
    pm = pretty_midi.PrettyMIDI(path)
    out = {}
    for inst in pm.instruments:
        for n in inst.notes:
            if not (lo <= n.pitch <= hi):
                continue
            s = int(round(n.start / SLOT_DUR))
            e = int(round(n.end / SLOT_DUR))
            d = max(1, min(e - s, SLOTS))
            s = max(0, s)
            k = (s, int(n.pitch))
            if k not in out or d > out[k][1]:
                out[k] = (s, d, int(n.pitch))
    return sorted(out.values())


def merge_sustains(notes, cap=SLOTS):
    """같은 피치의 인접 슬롯 지속음 병합 (드럼 제외)."""
    notes = sorted(notes)
    byp = {}
    for s, d, p in notes:
        byp.setdefault(p, []).append((s, d))
    out = []
    for p, ls in byp.items():
        ls.sort()
        cs, cd = ls[0]
        for s, d in ls[1:]:
            if s <= cs + cd:                      # 인접/1슬롯 갭 허용
                cd = max(cd, s + d - cs)
            else:
                out.append((cs, min(cd, cap), p)); cs, cd = s, d
        out.append((cs, min(cd, cap), p))
    return sorted(out)


def drum_notes(wav_path):
    """drums 스템 온셋 -> 킷 번호 (low<180Hz 킥, 180-6k 스네어/탑, >6k hats)."""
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
    out = {}
    for t in onsets:
        s = int(round(t / SLOT_DUR))
        f = min(int(t * sr / hop), len(low) - 1)
        l, m, h = low[f], mid[f], hi_[f]
        tot = l + m + h + 1e-9
        if l / tot > 0.62:
            kits = [36]                   # kick
        elif h / tot > 0.55:
            kits = [42]                   # hats
        elif m / tot > 0.45:
            kits = [38]                   # snare/tom
        else:
            kits = [49]                   # crash-ish
        # 저역+고역 동시 온셋(킥+하이햇 같은 중첩)은 두 킷 모두 기록
        if l / tot > 0.35 and h / tot > 0.30 and 36 not in kits and 42 not in kits:
            kits = [36, 42]
        for kit in kits:
            if (s, kit) not in out:
                out[(s, kit)] = True
    return sorted((s, 1, kit) for (s, kit) in out)


def pick_fret(midi, tun, used, nstr):
    best = None
    for idx in range(nstr):
        fr = midi - tun[idx]
        if 0 <= fr <= 22 and (idx + 1) not in used:
            if best is None or fr < best[1]:
                best = (idx + 1, fr)
    return best


def build():
    guitar = snapped_from_bp(os.path.join(BP, "bp_guitar", "guitar_basic_pitch.mid"), 40, 86)
    # 프렛 상한 22 기준 연주 가능 음역으로 자름 (1현 64+22=86이지만 병합·중복으로 조용히
    # 떨어지는 음들이 생기므로 84로 클램프 — 파싱 후 실존 검증까지 통과한 음만 악보에 남긴다)
    guitar = [n for n in guitar if n[2] <= 84]
    bass = snapped_from_bp(os.path.join(BP, "bp_bass", "bass_basic_pitch.mid"), 28, 55)
    vox = snapped_from_bp(os.path.join(BP, "bp_vocals", "vocals_basic_pitch.mid"), 55, 84)
    # 보컬은 여성 음역 실측 58~79대 — 82+는 데믹스 bleed/배음 오검출로 판정, 상한 80
    vox = [n for n in vox if n[2] <= 80]
    drums = drum_notes(os.path.join(STEMS, "drums.wav"))

    # 기타: 리듬(저역) vs 리드(고역 단선율) — 간단 규칙: <55 리듬, >=55 리드
    rhythm = [(s, d, p) for s, d, p in guitar if p < 55]
    lead = [(s, d, p) for s, d, p in guitar if p >= 55]
    bass = merge_sustains(bass)
    lead = merge_sustains(lead)
    rhythm = merge_sustains(rhythm)
    vox = merge_sustains(vox)

    last = max([n[0] for n in guitar + bass + vox + drums])
    global NBAR
    NBAR = (last // SLOTS) + 1
    dur = NBAR * SLOTS * SLOT_DUR
    print(f"NBAR={NBAR} dur={dur:.1f}s (요구 240~300s)")
    assert 240 <= dur < 300, (NBAR, dur)

    parts = []
    for name, notes, d in [("Lead", lead, False), ("Rhythm", rhythm, False),
                           ("Bass", bass, False), ("Drums", drums, True),
                           ("Vocal", vox, False)]:
        notes = [(s, dd, p) for s, dd, p in notes if 0 <= s < NBAR * SLOTS]
        parts.append({"name": name, "snapped": notes})
        print(f"[{name}] snapped={len(notes)}")
    return parts


if __name__ == "__main__":
    parts = build()
    json.dump({p["name"]: p["snapped"] for p in parts},
              open(os.path.join(HERE, "transcribed.json"), "w"))
    print("WROTE transcribed.json")
