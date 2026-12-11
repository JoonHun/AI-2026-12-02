# Stormbringer — DiffRhythm AI 실연주 버전

작성일: 2026-12-11 | 모델: ASLP-lab DiffRhythm 1.2 (Apache 2.0) + VAE + MuQ-MuLan

## 파일 (악기별 음원 개별 저장 포함)
| 파일 | 내용 |
|---|---|
| `lead.wav` | 리드 기타 (44.1kHz 스테레오, 95초) |
| `rhythm.wav` | 리듬 기타 파워코드 |
| `bass.wav` | 베이스 |
| `drums.wav` | 드럼 킷 |
| `mix.wav` | AI 생성 전체 믹스 (단독 트랙) |
| `mix_stems.wav` | 위 4개 스템을 가중치 합성해 다시 믹싱한 것 |
| `gen_diffrhythm.py` | 생성 스크립트 (재실행 가능) |
| `stormbringer.lrc` | 가사 파일 (보컬 실험용) |

## 재생성 명령
```
source ~/Project/05_yue2/.venv-diffrhythm/bin/activate
cd ~/Project/05_yue2/out/20261211_03
TORCHINDUCTOR_DISABLE=1 TORCH_COMPILE_DISABLE=1 python gen_diffrhythm.py
```
1트랙당 약 70초 (GB10 GPU, VAE는 CPU 폴백).

## GB10(arm64, sm_121) 대응으로 고친 것
| 위치 | 문제 | 수정 |
|---|---|---|
| `model/cfm.py` sample() | 가사 없으면 `max_duration=tensor([1.0])`(정규화) → `duration.clamp(max=1)`로 2048→1 프레임 축소, DiT concat `1 vs 2048` crash | 정규화 값(<=1)이면 `max_frames`로 교체 |
| `model/cfm.py` | `duration` 반복변수가 0-dim 텐서 → `torch.randn(Tensor,...)` TypeError | `torch.randn(int(dur),...)` |
| `infer_utils` 경로 | `get_reference_latent`가 fp32 제로 텐서 → fp16 모델과 torch.where 시 승격 | `.half()` |
| VAE 디코딩 | TorchScript fp32 모듈에 fp16 입력 → dtype 충돌; 큰 입력은 nvrtc `-arch` 오류(GB10) | fp32 + CPU 카피 디코딩(2.3s/청크) + 겹침 평균 이어붙이기 |
| torchaudio.save | torch 2.11은 torchcodec 필수 | soundfile로 교체 |
| torch 설치 | cu126 빌드는 GB10 커널 없음 | torch 2.11.0+cu128 (sm_120 포함) |

## 주의
- DiffRhythm은 스타일 프롬프트 기반 즉흥 생성이라 02 폴더 MIDI 곡과 악보 구조는 다름
- 스템은 악기별 프롬프트로 별도 생성 → 서로 마디 정렬 보장은 없음 (동기 원하면 mix.wav 사용)
