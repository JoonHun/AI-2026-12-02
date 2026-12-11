#!/usr/bin/env python
"""
DiffRhythm으로 Stormbringer 스타일의 헤비메탈 실오디오를 만든다.
- 악기별 stem(lead/rhythm/bass/drums)을 각각 생성 후 믹싱하여
  개별 wav + 전체 mix를 저장한다.
- DiffRhythm 자체는 믹스만 출력하므로 stems는 style_prompt를 악기별로
  바꿔 같은 길이로 생성한 후 겹친다. (stem 분리 모델은 별개)
"""
import sys, os, time
os.chdir(os.path.join(os.path.dirname(__file__), "diffrhythm_repo"))  # config/ 상대경로용
os.environ.setdefault("HF_HOME", "./pretrained")
sys.path.insert(0, ".")
sys.path.insert(0, "infer")

import torch
import torchaudio
from einops import rearrange
from infer_utils import (
    decode_audio, get_lrc_token, get_negative_style_prompt,
    get_reference_latent, get_style_prompt, prepare_model,
)

def vae_decode_full(latent, vae, chunk=64):
    """VAE 디코딩 (TorchScript fp32). GB10(sm_121)에서 TorchScript JIT 라지가
    nvrtc 아키텍처 오류를 내므로 CPU 카피로만 디코딩한다 (2.3s/청크)."""
    global _CPU_VAE
    with torch.inference_mode():
        if _CPU_VAE is None:
            import glob
            ck = glob.glob('pretrained/models--ASLP-lab--DiffRhythm-vae/snapshots/*/vae_model.pt')[0]
            _CPU_VAE = torch.jit.load(ck, map_location='cpu')
        out = _CPU_VAE.decode_export(latent.detach().cpu().contiguous())
        return out.to(latent.device)
_CPU_VAE = None


AUDIO_LEN = 95  # 95초 (base 모델 max_frames=2048)
OUTDIR = os.path.abspath(os.path.dirname(__file__))
device = "cuda" if torch.cuda.is_available() else "cpu"
if torch.cuda.is_available():
    torch.backends.cuda.matmul.allow_tf32 = True

cfm, tokenizer, muq, vae = prepare_model(2048, device)
print("models ready", device, flush=True)

def gen(prompt, seed, path):
    torch.manual_seed(seed)
    lrc = ""  # instrumental
    lrc_prompt, start_time, end_frame, song_duration = get_lrc_token(
        2048, lrc, tokenizer, AUDIO_LEN, device)
    style_prompt = get_style_prompt(muq, prompt=prompt)
    neg = get_negative_style_prompt(device)
    # 공식 infer.py와 동일 시그니처: cond=latent_prompt, text=lrc_prompt, duration=end_frame
    # (공식 코드: duration=end_frame, max_duration=song_duration — swap 주의)
    # 공식과 동일하게 2048 고정 길이로 생성 후, 요청 길이만큼 잘라 저장
    # (CFM이 cond=[1,2048,64] 대비 duration=[1,1]로 들어가면 DiT concat에서 깨짐 —
    #  공식 infer.py는 max_frames와 duration이 같은 경로만 통과한다.)
    latent_prompt, pred_frames = get_reference_latent(device, 2048, False, None, None, vae)
    latent_prompt = latent_prompt.half()
    # duration는 plain int만 넘긴다. float(1.0)을 넘기면 clamp(max=...)에서
    # 정수 duration이 1.0으로 클램프되어 1프레임만 생성된다 (2048→1 침묵 버그).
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
            # VAE는 TorchScript fp32 모듈 → latent을 fp32로 올린다
            latent = latent.to(torch.float32).transpose(1, 2)  # [b d t]
            # GB10 TorchScript nvrtc 방어: 128프레임 청크로 분할 디코딩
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
            # overlap-ave로 이어붙이기
            total = D * 2048
            dev_w = outs_w[0][1].device
            acc = torch.zeros(1, 2, total, device=dev_w)
            cnt = torch.zeros(1, 1, total, device=dev_w)
            for pos, w in outs_w:
                if pos + win >= D:  # 마지막은 끝에만
                    t_end = total; t_start = t_end - w.shape[2]
                else:
                    t_start = pos * 2048; t_end = t_start + w.shape[2]
                acc[:, :, t_start:t_end] += w
                cnt[:, :, t_start:t_end] += 1
            wav = acc / cnt.clamp(min=1)
            wav = rearrange(wav, "b d n -> d (b n)")
            wav = wav[:, :target_len]  # 95초로 자름
            wav = (wav / torch.max(torch.abs(wav))).clamp(-1, 1)
            outs.append(wav)
        wav = torch.clamp(outs[0], -1, 1).cpu()
        import soundfile as sf; sf.write(path, wav.T.numpy(), 44100)
    print("saved", path, wav.shape, "sr=44100", flush=True)
    return wav

MIX = "heavy metal, fast, distorted electric guitars, galloping double kick drums, driving bass, epic, instrumental, no vocals, 150 BPM"
# 악기별 stem: 프롬프트를 바꿔 생성 (같은 seed → 스타일 일관성)
parts = {
    "lead.wav":   "heavy metal lead electric guitar solo, epic, fast runs, distorted, instrumental",
    "rhythm.wav": "heavy metal rhythm guitar, palm-muted power chords gallop, distorted, instrumental",
    "bass.wav":   "heavy metal bass guitar, driving distorted bass riff, instrumental",
    "drums.wav":  "heavy metal drum kit, fast double kick, snare, crash cymbals, instrumental",
}
seeds = {"lead.wav": 11, "rhythm.wav": 12, "bass.wav": 13, "drums.wav": 14}

stems = {}
for fn, pr in parts.items():
    t0 = time.time()
    stems[fn] = gen(pr, seeds[fn], os.path.join(OUTDIR, fn))
    print(f"{fn} {time.time()-t0:.1f}s", flush=True)

mix = gen(MIX, 7, os.path.join(OUTDIR, "mix.wav"))

# 간단한 믹싱
import numpy as np
def norm(x): return x / (torch.max(torch.abs(x)) + 1e-9)
w = {"lead.wav": 1.0, "rhythm.wav": 0.9, "bass.wav": 0.85, "drums.wav": 0.8}
acc = torch.zeros(2, mix.shape[1])
for fn, wt in w.items():
    s = stems[fn]
    if s.shape != mix.shape:
        n = min(s.shape[-1], acc.shape[-1])
        tmp = torch.zeros(2, acc.shape[-1]); tmp[:, :n] = s[:, :n]; s = tmp
    acc += norm(s) * wt
acc = norm(acc) * 0.95
import soundfile as sf; sf.write(os.path.join(OUTDIR,"mix_stems.wav"), acc.T.cpu().numpy(), 44100)
print("saved mix_stems.wav (stems sum)", flush=True)
print("ALL DONE", flush=True)
