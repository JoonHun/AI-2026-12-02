# -*- coding: utf-8 -*-
"""믹스 raw 전사(20초 청크 13개)를 고음 단선율 후보와 Lead 대조 → 결손 목록 산출.

목표: "몇 개 음이 누락"의 정량 근거. raw 믹스에서 검출된 고음(>=62) 온셋 중
Lead에도 Rhythm에도 없는 (bar,slot,midi)를 결손으로 보고하고,
Lead에 자동 보충할 후보(단선율맥락: 좌우 ±2슬롯에 Lead 음이 있는 경우)를 뽑는다.
"""
import glob, os, json
import numpy as np
import soundfile as sf
import pretty_midi

HERE = os.path.dirname(os.path.abspath(__file__))
BPM = 144.23
SD = 60.0 / BPM / 4.0


def yin_melody(wav, sr, fmin=130.0, fmax=1600.0):
    """YIN f0 궤적(슬롯당) — 마디 RMS 게이트용으로 사용."""
    import librosa
    f0 = librosa.yin(wav, fmin=fmin, fmax=fmax, sr=sr, frame_length=2048)
    times = librosa.frames_to_time(np.arange(len(f0)), sr=sr, hop_length=512)
    return times, f0


def dominant_pitch(times, f0, s0, s1, sr, fmin=130.0, fmax=1600.0):
    """슬롯 구간 [s0,s1)의 최빈 피치(반음) — 없으면 None."""
    m = (times >= s0 * SD) & (times < s1 * SD)
    v = f0[m]
    ok = (v > fmin + 1) & (v < fmax - 1)
    if ok.sum() < max(2, int(0.3 * m.sum())):
        return None
    midi = np.round(12 * np.log2(v[ok] / 440.0)) + 69
    vals, counts = np.unique(midi, return_counts=True)
    return int(vals[counts.argmax()])

def bp_notes(path, lo, hi):
    pm = pretty_midi.PrettyMIDI(path)
    out = {}
    for inst in pm.instruments:
        for n in inst.notes:
            if lo <= n.pitch <= hi:
                s = max(0, int(round(n.start / SD)))
                d = max(1, min(int(round(n.end / SD)) - s, 16))
                k = (s, int(n.pitch))
                if k not in out or d > out[k][1]:
                    out[k] = (s, d, int(n.pitch))
    return list(out.values())

raw = []
for f in sorted(glob.glob(os.path.join(HERE, "bp_raw", "raw_*", "raw_*_basic_pitch.mid"))):
    off = int(os.path.basename(os.path.dirname(f)).split("_")[1])
    for s, d, p in bp_notes(f, 62, 92):
        raw.append((s + int(off / SD), d, p))
raw = sorted(set(raw))

data = json.load(open(os.path.join(HERE, "transcribed.json")))
lead = {(s, p) for s, d, p in data["Lead"]}
lead_ss = {s for s, d, p in data["Lead"]}
rhy = {(s, p) for s, d, p in data["Rhythm"]}
bass = {(s, p) for s, d, p in data["Bass"]}
vox = {(s, p) for s, d, p in data["Vocal"]}
drum = {s for s, d, p in data["Drums"]}

missing = []
for s, d, p in raw:
    if (s, p) in lead or (s, p) in rhy or (s, p) in bass:
        continue
    # 보컬 라인 노트(같은 슬롯 근접)는 리드가 아님
    if any(abs(s - s2) <= 1 and abs(p - p2) <= 2 for s2, p2 in vox):
        continue
    near_lead = any(abs(s - ls) <= 3 for ls in lead_ss)
    if not near_lead:
        continue
    missing.append((s, d, p, near_lead))

# 게이트 A: 고음 에너지가 실제로 있는 슬롯인가 (guitar+other+mix 대역 RMS)
mix, sr = sf.read(os.path.join(HERE, "gaseum_full.wav"))
mix = mix.mean(axis=1)
def hi_energy(s0):
    a = int(s0 * SD * sr); b = int((s0 + 1) * SD * sr)
    seg = mix[a:b]
    if seg.size < 200:
        return 0.0
    S = np.abs(np.fft.rfft(seg * np.hanning(seg.size)))
    F = np.fft.rfftfreq(seg.size, 1.0 / sr)
    return float(np.sqrt((S[(F >= 300) & (F <= 2400)] ** 2).mean() + 1e-12))
eref = np.percentile([hi_energy(s) for s in range(0, 2400, 37)], 60)
missing = [m for m in missing if hi_energy(m[0]) >= eref]

# 게이트 B: YIN으로 슬롯 지배 피치를 재확인 — raw BP 피치와 ±1반음 이내면 승인
times, f0 = yin_melody(mix, sr)
verified = []
for s, d, p, _ in missing:
    dom = dominant_pitch(times, f0, s, s + 1, sr)
    if dom is not None and abs(dom - p) <= 1:
        verified.append((s, d, p))
print(f"raw 고음(62-92) 온셋: {len(raw)} / 리드근접 미커버: {len([m for m in missing])}(게이트A 후)")
print(f"YIN 재확인 통과(자동보충 확정): {len(verified)}")

# 마디 단위 요약
from collections import Counter
c = Counter(m[0] // 16 + 1 for m in verified)
print("자동보충 후보 마디 분포:", dict(sorted(c.items())))
json.dump(verified, open(os.path.join(HERE, "lead_missing.json"), "w"))
print("WROTE lead_missing.json")
