#!/usr/bin/env python
"""가슴만 알죠 — DiffRhythm 보컬 발라드 실오디오 생성 (05 라운드).

03 라운드(Stormbringer) 검증 코드 재사용:
- get_lrc_token(2048, lrc_path, tok, AUDIO_LEN, dev) — 가사 LRC 경로
- prepare_model(2048, dev), CPU TorchScript VAE 청크 디코딩(GB10 nvrtc 우회)
- duration=2048 int 고정 (float 1.0 버그 회피)
AUDIO_LEN=250s (4:10) — 요구 4:00~5:00.
"""
import sys, os, time
os.chdir(os.path.join(os.path.dirname(__file__), "..", "20261211_03", "diffrhythm_repo"))
os.environ.setdefault("HF_HOME", "./pretrained")
sys.path.insert(0, ".")
sys.path.insert(0, "infer")

import torch
from einops import rearrange
from infer_utils import (
    get_lrc_token, get_negative_style_prompt,
    get_reference_latent, get_style_prompt, prepare_model,
)

OUTDIR = os.path.abspath(os.path.join(os.path.dirname(__file__)))
LRC = os.path.join(OUTDIR, "gaseum.lrc")
AUDIO_LEN = 95   # base 모델 max_frames=2048 ≈ 95초 상한 (250 요청 시 모델이 95초로 생성 — 실측)
device = "cuda" if torch.cuda.is_available() else "cpu"
if torch.cuda.is_available():
    torch.backends.cuda.matmul.allow_tf32 = True

cfm, tokenizer, muq, vae = prepare_model(2048, device)
print("models ready", device, flush=True)

_CPU_VAE = None
def vae_decode_full(latent, vae):
    global _CPU_VAE
    with torch.inference_mode():
        if _CPU_VAE is None:
            import glob
            ck = glob.glob('pretrained/models--ASLP-lab--DiffRhythm-vae/snapshots/*/vae_model.pt')[0]
            _CPU_VAE = torch.jit.load(ck, map_location='cpu')
        out = _CPU_VAE.decode_export(latent.detach().cpu().contiguous())
        return out.to(latent.device)

def gen(prompt, seed, path, lrc=""):
    torch.manual_seed(seed)
    lrc_prompt, start_time, end_frame, song_duration = get_lrc_token(
        2048, lrc, tokenizer, AUDIO_LEN, device)
    style_prompt = get_style_prompt(muq, prompt=prompt)
    neg = get_negative_style_prompt(device)
    latent_prompt, pred_frames = get_reference_latent(device, 2048, False, None, None, vae)
    latent_prompt = latent_prompt.half()
    with torch.inference_mode():
        latents, _ = cfm.sample(
            cond=latent_prompt, text=lrc_prompt, duration=2048,
            style_prompt=style_prompt, max_duration=song_duration,
            song_duration=song_duration, negative_style_prompt=neg,
            steps=32, cfg_strength=4.0, start_time=start_time,
            latent_pred_segments=pred_frames, batch_infer_num=1,
        )
        outs = []
        target_len = int(AUDIO_LEN * 44100)
        for latent in latents:
            latent = latent.to(torch.float32).transpose(1, 2)
            D = latent.shape[2]
            hop = 96; win = 128
            outs_w = []
            pos = 0
            with torch.inference_mode():
                while pos < D:
                    seg = latent[:, :, pos:pos+win]
                    if seg.shape[2] < win:
                        seg = latent[:, :, -win:]
                    w = vae_decode_full(seg, vae)
                    outs_w.append((pos, w))
                    if pos + win >= D: break
                    pos += hop
            total = D * 2048
            dev_w = outs_w[0][1].device
            acc = torch.zeros(1, 2, total, device=dev_w)
            cnt = torch.zeros(1, 1, total, device=dev_w)
            for pos, w in outs_w:
                if pos + win >= D:
                    t_end = total; t_start = t_end - w.shape[2]
                else:
                    t_start = pos * 2048; t_start = max(0, t_start); t_end = t_start + w.shape[2]
                acc[:, :, t_start:t_end] += w
                cnt[:, :, t_start:t_end] += 1
            wav = acc / cnt.clamp(min=1)
            wav = rearrange(wav, "b d n -> d (b n)")
            wav = wav[:, :target_len]
            wav = (wav / torch.max(torch.abs(wav))).clamp(-1, 1)
            outs.append(wav)
        wav = torch.clamp(outs[0], -1, 1).cpu()
    import soundfile as sf; sf.write(path, wav.T.numpy(), 44100)
    print("saved", path, wav.shape, "sr=44100", flush=True)
    return wav

MIX = ("Korean metal power ballad, emotional female power vocalist, belting chorus, "
       "clean G minor, 72 BPM, distorted electric guitar power chords, soaring lead guitar, "
       "driving bass, half-time rock drums with big snare, epic build, clear bright mix, realistic studio recording")
STEMS = {
    "lead.wav":   ("heavy metal lead electric guitar melody, soaring bends, G minor, 72 BPM, "
                   "clean bright overdrive tone, no drums, no vocals, no bass", 21),
    "rhythm.wav": ("heavy metal rhythm guitar palm-muted power chords, G minor, 72 BPM, "
                   "distorted, no drums, no vocals, no lead", 22),
    "bass.wav":   ("distorted metal bass guitar root notes groove, G minor, 72 BPM, "
                   "no drums, no guitar, no vocals", 23),
    "drums.wav":  ("rock ballad drum kit, kick snare ride, big emotional ballad grooves, 72 BPM, "
                   "no guitar, no bass, no vocals", 24),
}

jobs = [("vocal_mix.wav", MIX, 17, LRC)] + [(k, v[0], v[1], "") for k, v in STEMS.items()]
res = {}
for fn, pr, sd, lr in jobs:
    t0 = time.time()
    res[fn] = gen(pr, sd, os.path.join(OUTDIR, fn), lrc=lr)
    print(f"{fn} {time.time()-t0:.1f}s", flush=True)

# stem 합성 믹스 (보컬은 vocal_mix에서 차감근사 대신 풀믹스를 메인으로 두고,
# 악기 stem만 합성해 mix_stems.wav 로 별도 저장)
import torch as T
def norm(x): return x / (T.max(T.abs(x)) + 1e-9)
w = {"lead.wav": 1.0, "rhythm.wav": 0.9, "bass.wav": 0.85, "drums.wav": 0.8}
acc = T.zeros(2, res["vocal_mix.wav"].shape[1])
for fn, wt in w.items():
    s = res[fn]
    if s.shape != acc.shape:
        n = min(s.shape[-1], acc.shape[-1])
        tmp = T.zeros(2, acc.shape[-1]); tmp[:, :n] = s[:, :n]; s = tmp
    acc += norm(s) * wt
acc = norm(acc) * 0.95
import soundfile as sf
sf.write(os.path.join(OUTDIR, "mix_stems.wav"), acc.T.cpu().numpy(), 44100)
print("saved mix_stems.wav", flush=True)
print("ALL DONE", flush=True)
