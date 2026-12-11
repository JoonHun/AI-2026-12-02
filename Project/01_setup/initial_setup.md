# AI TOP Atom 초기 설정 문서

| 항목 | 날짜 |
|------|------|
| **작성일** | 2026-12-02 |
| **최종 업데이트** | 2026-12-02 |

> 참조 문서: [Serve LLMs with vLLM on One Device — Intermediate (DGX Spark)](https://build.nvidia.com/spark/vllm/intermediate)

---

## 1. 개요

AI TOP Atom (GB10 기반, 128GB 통합 메모리) 서버의 초기 설정을 기록한 문서입니다. NVIDIA 공식 가이드를 참조하여 vLLM 기반 LLM 인퍼런스 서버를 구축하고, Samba 파일을 설정하여 Windows PC에서 파일에 접근할 수 있도록 구성했습니다.

### 구성 요약

| 구성 요소 | 내용 |
|-----------|------|
| **NVIDIA Sync** | Windows PC ↔ Atom 간 SSH 터널/포트 포워딩 |
| **Docker** | vLLM 컨테이너 구동 |
| **Hugging Face CLI** | 모델 다운로드 및 캐시 관리 |
| **vLLM** | Qwen3.8-27B-NVFP4 인퍼런스 서버 (Docker) |
| **Cherry Studio** | Windows용 오픈소스 AI 클라이언트 (채팅·요약) |
| **Hermes Gateway** | 로컬 LLM 에이전트 게이트웨이 |
| **Samba** | Windows 파일 공유 (홈 디렉터리) |

---

## 2. 시스템 정보

| 항목 | 값 |
|------|-----|
| **기기** | AI TOP Atom (DGX Spark) |
| **호스트명** | spark |
| **OS** | Ubuntu 24.04.3 LTS (ARM64) |
| **GPU** | NVIDIA GB10 (Grace-Blackwell 통합 SoC) |
| **통합 메모리** | 128 GB (CPU/GPU 공유) |
| **CPU 코어** | 20 |
| **GPU 드라이버** | 580.95.05 |
| **CUDA** | 13.0 |
| **네트워크 IP** | `192.168.219.115/24` |
| **디스크** | 916 GB NVMe (`/dev/nvme0n1p2`) |
| **사용자** | `joons` |

> GB10은 CPU/GPU 통합 SoC이므로 `nvidia-smi`가 개별 VRAM을 "Not Supported"로 표시합니다. 모델 가중치와 KV 캐시는 통합 메모리에서 할당됩니다.

---

## 3. NVIDIA Sync 설정

NVIDIA Sync는 데스크톱 앱으로, 원격 Linux 기기에 SSH 연결하고 앱을 실행하는 도구입니다. Windows PC에서 Atom의 vLLM 서버를 제어하기 위해 사용됩니다.

### 3.1 설치 위치

| 위치 | 역할 |
|------|------|
| **Windows PC** | NVIDIA Sync 데스크톱 앱 설치 |
| **AI TOP Atom** | 연결 대상 (SSH 서버) |

### 3.2 Atom 추가 방법

Windows PC에서 NVIDIA Sync를 열고 아래 정보로 Atom을 추가합니다.

| 항목 | 값 |
|------|-----|
| **Name** | `AI TOP Atom` (임의) |
| **Hostname/IP** | `192.168.219.115` |
| **Username** | `joons` |
| **Password** | Unix 사용자 비밀번호 |

> SSH 키를 사용하는 경우, 먼저 SSH alias를 설정한 후 Sync에서 Import 방식으로 추가합니다.

### 3.3 Docker 그룹 권한

Sync가 Docker 그룹 추가를 요청하면 **Confirm**을 클릭합니다.

```
joons adm sudo audio dip plugdev users lpadmin docker
```

> Docker 그룹은 sudo 없이 root 권한을 부여하므로 보안 위험이 있습니다. (NVIDIA 공식 경고)

### 3.4 Sync 기능

- SSH 터널 자동 설정
- 포트 포워딩 (컨테이너 8000 → 노트북 localhost:8000)
- 커스텀 앱 실행/중지
- 터미널 접근

### 3.5 vLLM 커스텀 앱 (실행 스크립트)

NVIDIA Sync에 vLLM 서버를 커스텀 앱으로 등록했습니다. Sync UI에서 Start/Stop으로 컨테이너를 제어할 수 있습니다.

#### 스크립트 출처 및 수정 내용

| 항목 | 값 |
|------|-----|
| **출처** | [sync-vllm-spark-128gb-qwen38-27b.sh](https://raw.githubusercontent.com/NVIDIA/dgx-spark-playbooks/refs/heads/main/nvidia/playbook-vllm/assets/sync-vllm-spark-128gb-qwen38-27b.sh) (공식 128GB Qwen3.8 27B 스크립트) |
| **수정 내용** | `--host 127.0.0.1` → `--host 0.0.0.0` |

> **수정 이유**: 공식 스크립트는 `127.0.0.1`(loopback)에만 바인딩하므로 Sync SSH 터널을 통해서만 접근 가능합니다. `0.0.0.0`으로 수정하면 Windows PC에서 `http://192.168.219.115:8000/v1`로 **직접 접속**할 수 있어 Cherry Studio가 터널 없이도 vLLM을 호출할 수 있습니다.

#### Sync에서 종료/재실행 동작

| 동작 | 내부 처리 |
|------|-----------|
| **Start** | `docker rm -f` 후 컨테이너 재생성 → `docker wait` 대기 (앱 실행 유지) |
| **Stop** | 스크립트 종료 → cleanup trap이 `docker stop && docker rm` 실행 |

> 앱의 생명주기가 컨테이너에 묶여 있어 Sync에서 끄면 컨테이너도 같이 종료됩니다.

#### Docker restart policy와의 관계

| 상황 | 동작 |
|------|------|
| Sync에서 Stop | `docker stop` = 수동 중지 → `unless-stopped`가 기억하여 부팅 시 자동 기동 ❌ |
| 컨테이너 크래시 | Docker가 자동 재시작 (Sync 앱 상태와 무관) |
| Atom 재부팅 | Docker가 컨테이너 자동 기동, Sync 앱 상태는 "꺼져 있음"으로 표시될 수 있음 |

---

## 4. Docker 설정

### 4.1 Docker 정보

| 항목 | 값 |
|------|-----|
| **버전** | 28.5.1 |
| **GPU 드라이버** | 580.95.05 |
| **CUDA** | 13.0 |
| **컨테이너 이름** | `vllm-spark-128gb-qwen38-27b` |
| **이미지** | `nvcr.io/nvidia/vllm:26.10.pre1-py3` |
| **vLLM 버전** | 0.31.0 |

### 4.2 컨테이너 실행 옵션

```bash
docker run -d \
  --name vllm-spark-128gb-qwen38-27b \
  --gpus all \
  --ipc host \
  --network host \
  --shm-size=16g \
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  --entrypoint "" \
  -e "HF_TOKEN=" \
  -v "/home/joons/.cache/huggingface:/root/.cache/huggingface" \
  nvcr.io/nvidia/vllm:26.10.pre1-py3 \
  vllm serve nvidia/Qwen3.8-27B-NVFP4 \
    --host 127.0.0.1 \
    --port 8000 \
    --kv-cache-dtype fp8 \
    --max-model-len 262144 \
    --max-num-seqs 8 \
    --async-scheduling \
    --enable-flashinfer-autotune \
    --gpu-memory-utilization 0.60 \
    --kernel-config '{"linear_backend":"nvfp4_dynamic","nvfp4_dynamic_max_tokens":16,"unquantized_linear_backend":"flashinfer_cudnn","linear_backend_per_quant":{"fp8_w8a8":"cutlass"}}' \
    --speculative-config '{"method":"dflash","model":"z-lab/Qwen3.8-27B-DFlash2","num_speculative_tokens":7,"draft_sample_method":"probabilistic","rejection_sample_method":"standard"}' \
    --compilation-config '{"pass_config":{"fuse_act_quant":true},"max_cudagraph_capture_size":64}' \
    --reasoning-parser qwen3 \
    --tool-call-parser qwen3_xml \
    --enable-auto-tool-choice
```

### 4.3 주요 옵션 설명

| 옵션 | 값 | 설명 |
|------|-----|------|
| `--gpus all` | 전체 GPU | GB10 GPU 사용 |
| `--ipc host` | 호스트 IPC | 프로세스 간 통신 공유 |
| `--network host` | 호스트 네트워크 | 컨테이너가 호스트 IP로 직접 리스닝 |
| `--shm-size=16g` | 16GB | 공유 메모리 (모델 로딩용) |
| `--ulimit memlock=-1` | 무제한 | 메모리 로킹 제한 해제 (GPU 메모리 매핑용) |
| `-v ~/.cache/huggingface` | HF 캐시 마운트 | 모델 가중치 재사용 |

---

## 5. Hugging Face CLI 설정

### 5.1 설치 확인

```bash
hf --help
```

### 5.2 인증

```bash
hf login
```

토큰 저장 위치: `/home/joons/.cache/huggingface/token`

### 5.3 모델 다운로드

```bash
hf download nvidia/Qwen3.8-27B-NVFP4
```

### 5.4 캐시 구조

```
/home/joons/.cache/huggingface/hub/
├── models--nvidia--Qwen3.8-27B-NVFP4    (메타/인덱스, 11 MB)
├── models--z-lab--Qwen3.8-27B-DFlash2   (스펙추레이티브 draft, 3.6 GB)
└── blobs/                                (실제 가중치 데이터)
```

> 주 모델 가중치는 컨테이너 내부에 로드되며, HF 캐시는 메타데이터와 draft 모델만 포함합니다.

---

## 6. vLLM 인퍼런스 서버

### 6.1 모델 구성

| 항목 | 값 |
|------|-----|
| **주 모델** | `nvidia/Qwen3.8-27B-NVFP4` |
| **양자화** | NVFP4 (NVIDIA 4-bit floating point) |
| **스펙추레이티브 디코딩** | `z-lab/Qwen3.8-27B-DFlash2` (draft model) |
| **컨텍스트 길이** | 262,144 tokens (256K) |
| **동시 시퀀스** | 최대 8개 |

### 6.2 NVFP4 Dynamic Kernel 구성

```json
{
  "linear_backend": "nvfp4_dynamic",
  "nvfp4_dynamic_max_tokens": 16,
  "unquantized_linear_backend": "flashinfer_cudnn",
  "linear_backend_per_quant": {
    "fp8_w8a8": "cutlass"
  }
}
```

| 키 | 설명 |
|----|------|
| `linear_backend` | NVFP4 동적 양자화 백엔드 |
| `nvfp4_dynamic_max_tokens` | NVFP4 동적 양자화 최대 토큰 (16) |
| `unquantized_linear_backend` | 비양자화 레이어용 FlashInfer cuDNN 백엔드 |
| `linear_backend_per_quant.fp8_w8a8` | FP8 W8A8 레이어용 CUTLASS 백엔드 |

### 6.3 스펙추레이티브 디코딩 구성

```json
{
  "method": "dflash",
  "model": "z-lab/Qwen3.8-27B-DFlash2",
  "num_speculative_tokens": 7,
  "draft_sample_method": "probabilistic",
  "rejection_sample_method": "standard"
}
```

| 파라미터 | 설명 |
|----------|------|
| `method` | DFlash 스펙추레이티브 디코딩 알고리즘 |
| `model` | Draft 모델 (주 모델보다 작고 빠름) |
| `num_speculative_tokens` | 1회 드래프트 시 7개 토큰 예측 |
| `draft_sample_method` | 확률적 샘플링 |
| `rejection_sample_method` | 표준 리젝션 샘플링 |

> 스펙추레이티브 디코딩은 작은 draft 모델로 토큰을 미리 예측한 후, 큰 주 모델로 검증하는 방식입니다. 예측된 토큰이 검증되면 한 번에 여러 토큰이 받아서 인퍼런스 속도가 빨라집니다.

### 6.4 컴파일 구성

```json
{
  "pass_config": {
    "fuse_act_quant": true
  },
  "max_cudagraph_capture_size": 64
}
```

| 키 | 설명 |
|----|------|
| `fuse_act_quant` | activation quantization 패스 후속 (성능 최적화) |
| `max_cudagraph_capture_size` | CuDAGraph 캡처 최대 크기 |

### 6.5 KV 캐시

| 항목 | 값 |
|------|-----|
| **KV 캐시 타입** | FP8 |
| **KV 캐시 총 토큰** | 908,052 |
| **GPU 블록 수** | 2,546 |
| **블록 크기** | 1,648 tokens |
| **GPU 메모리 사용률** | 0.60 (60%) |

### 6.6 기타 옵션

| 옵션 | 값 | 설명 |
|------|-----|------|
| `--async-scheduling` | ✅ | 비동기 스케줄링 (latency 감소) |
| `--enable-flashinfer-autotune` | ✅ | FlashInfer 자동 튜닝 |
| `--reasoning-parser` | `qwen3` | Qwen3 추론 (thinking) 파서 |
| `--tool-call-parser` | `qwen3_xml` | Qwen3 XML tool call 파서 |
| `--enable-auto-tool-choice` | ✅ | 자동 tool 선택 |

### 6.7 API 엔드포인트

| 엔드포인트 | 설명 |
|-----------|------|
| `http://localhost:8000/v1/models` | 모델 목록 |
| `http://localhost:8000/v1/chat/completions` | 채팅 완료 (OpenAI 호환) |
| `http://localhost:8000/v1/completions` | 텍스트 생성 |
| `http://localhost:8000/metrics` | Prometheus 메트릭 |
| `http://localhost:8000/health` | 헬스 체크 |

### 6.8 API 테스트

```bash
# 모델 목록 확인
curl http://localhost:8000/v1/models

# 채팅 요청
curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "nvidia/Qwen3.8-27B-NVFP4",
    "messages": [{"role": "user", "content": "안녕하세요"}],
    "max_tokens": 256
  }'
```

---

## 7. Hermes Agent 설치 및 Gateway 설정

Hermes Agent는 로컬 vLLM 서버를 통해 LLM 인퍼런스를 사용하는 에이전트 프레임워크입니다. AI TOP Atom에 설치한 후 로컬 vLLM과 연결하고, Windows의 Hermes Desktop이 접속할 수 있도록 원격 서버(hermes serve) 및 게이트웨이를 실행합니다.

> 현재 실행 중인 vLLM 컨테이너에는 Hermes가 도구(Tool)를 호출하는 데 필수인 `--enable-auto-tool-choice`와 `--tool-call-parser qwen3_xml` 옵션이 이미 적용되어 있어 별도의 vLLM 수정 없이 바로 연결됩니다.

### 7.1 설치

#### 설치 명령어

AI TOP Atom 터미널 (SSH 또는 NVIDIA Sync Terminal)에서 공식 설치 스크립트를 실행합니다.

```bash
curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
source ~/.bashrc
```

#### 설치 시 주의사항

- 설치 도중 터미널 마법사(Wizard)가 자동으로 실행되면 **Ctrl+C**로 빠져나오거나, **Custom endpoint**를 선택해 아래 7.2의 정보를 입력합니다.
- 정상 설치 확인: `hermes --version` 입력 시 버전이 출력되면 완료

#### 설치 정보

| 항목 | 값 |
|------|-----|
| **버전** | v0.23.6 (2026.9.24, stable) |
| **설치 경로** | `/home/joons/.hermes/hermes-agent` |
| **Python** | 3.14.9 |
| **설치 방식** | git |
| **Hermes Home** | `/home/joons/.hermes` |

### 7.2 로컬 vLLM 연결

AI TOP Atom 내부에서 Hermes와 vLLM이 함께 돌아가므로 `localhost:8000`으로 바로 연결합니다.

#### 설정 명령어

```bash
hermes config set model.provider custom
hermes config set model.base_url http://localhost:8000/v1
hermes config set model.default nvidia/Qwen3.8-27B-NVFP4
```

#### 연결 테스트

```bash
hermes -z "Reply exactly HERMES_OK"
```

> `HERMES_OK`가 답변으로 돌아오면 vLLM과 Hermes 연결이 완료된 것입니다.

#### 최종 설정 값

`/home/joons/.hermes/config.yaml`:

```yaml
model:
  provider: "custom"
  base_url: "http://localhost:8000/v1"
  default: "nvidia/Qwen3.8-27B-NVFP4"
```

### 7.3 원격 서버 (hermes serve) 실행

Windows의 Hermes Desktop에서 Remote gateway 모드로 AI TOP Atom에 접속하기 위해, ATOM에서 `hermes serve` (기본 포트 9119)가 백그라운드로 실행되어야 합니다.

#### 실행 명령어

```bash
hermes serve --host 0.0.0.0 --port 9119
```

#### Windows Hermes Desktop 연결

| 항목 | 값 |
|------|-----|
| **Gateway 주소** | `http://192.168.219.115:9119` (또는 Tailscale 주소) |
| **세션 토큰** | 터미널에 출력된 토큰 |

- 기존에 Windows 앱에 입력해 두었던 주소와 세션 토큰이 그대로 유지되어 있으면 바로 연결됩니다.
- 토큰이 새로 발급된 경우, 터미널에 출력된 새 토큰을 복사해 **Windows Hermes Desktop → Settings → Gateway (Remote gateway)** 칸에 붙여넣고 저장합니다.

#### Gateway 상태

| 항목 | 값 |
|------|-----|
| **Gateway 포트** | `0.0.0.0:9119` |
| **Gateway 상태** | running |
| **PID** | 63403 |
| **활성 프로필** | `default` |

### 7.4 아키텍처

```
Windows PC
    ├── Cherry Studio (AI 클라이언트)
    │       │
    │       │  OpenAI API
    │       ▼
    ├── Hermes Desktop (에이전트 GUI)
    │       │
    │       │  네트워크 (SSH 터널 via NVIDIA Sync)
    ▼
AI TOP Atom
    │
    ├── Hermes Gateway (:9119)
    │       │
    │       │  OpenAI API
    │       ▼
    ├── vLLM Container (:8000)
    │       │
    │       ├── Qwen3.8-27B-NVFP4 (주 모델)
    │       └── Qwen3.8-27B-DFlash2 (draft)
    │
    └── Samba (:445, :139, :137, :138)
```

---

## 8. Cherry Studio 설정 (Windows)

Cherry Studio는 오픈소스 AI 워크스테이션으로, ChatGPT처럼 대화하고 문서를 요약할 수 있는 데스크톱 앱입니다. Windows용 설치 파일(.exe)만 실행하면 별도 Docker나 Python 설치 없이 바로 사용할 수 있습니다.

### 8.1 설치

| 항목 | 값 |
|------|-----|
| **웹사이트** | https://cherryai.com/ |
| **GitHub** | https://github.com/CherryHQ/cherry-studio |
| **설치 파일** | `Cherry-Studio-x.x.x-setup.exe` (Windows) |
| **플랫폼** | Windows / macOS |

1. https://cherryai.com/download 에서 Windows용 설치 파일 다운로드
2. `Cherry-Studio-x.x.x-setup.exe` 실행 후 설치
3. Cherry Studio 실행

### 8.2 AI TOP Atom 서버 연결

Cherry Studio에서 vLLM 서버를 연결합니다.

| 항목 | 값 |
|------|-----|
| **제공자 유형** | OpenAI |
| **이름** | `AI TOP ATOM` (임의) |
| **API 키** | `empty` (빈 값 또는 임의 문자) |
| **API 주소 (Base URL)** | `http://192.168.219.115/v1` |

> Base URL에 `/v1`이 반드시 뒤에 붙어야 합니다.

#### 설정 단계

1. Cherry Studio 실행
2. 왼쪽 아래 톱니바퀴(설정) 클릭
3. **모델 제공자 (Model Provider)** 선택
4. 목록 맨 아래 **추가 (Add)** 클릭
5. 제공자 유형을 **OpenAI**로 선택
6. 이름 입력 (예: `AI TOP ATOM`)
7. API 키 입력 (empty 또는 임의 문자)
8. API 주소 입력: `http://192.168.219.115/v1`
9. 저장

### 8.3 모델 등록

1. 아래쪽 **관리 (Manage)** 버튼 클릭
2. AI TOP Atom에 떠 있는 `nvidia/Qwen3.8-27B-NVFP4` 모델이 자동으로 목록에 표시
3. `+` 버튼을 눌러 모델 추가
4. 메인 채팅 화면으로 돌아가 상단에서 모델 선택

### 8.4 사용

모델 선택 후 바로 대화할 수 있습니다. 문서 요약, 번역, 코드 작성 등 ChatGPT와 유사한 기능을 제공합니다.

---

## 9. Samba 파일 공유 설정

### 9.1 공유 정보

| 항목 | 값 |
|------|-----|
| **공유 이름** | `joons` |
| **공유 경로** | `/home/joons` |
| **쓰기 권한** | 허용 |
| **유효 사용자** | `joons` |
| **Samba 버전** | 4.19.5-2 (Ubuntu) |

### 9.2 smb.conf 추가 내용

`/etc/samba/smb.conf` 파일 끝에 추가:

```ini
[joons]
   comment = Joons Home
   path = /home/joons
   browseable = yes
   read only = no
   writeable = yes
   valid users = joons
   create mask = 0644
   directory mask = 0755
   force user = joons
```

### 9.3 Samba 사용자

| 항목 | 값 |
|------|-----|
| **사용자명** | `joons` |
| **User SID** | `S-1-5-21-4029155161-1904115697-2962513524-1000` |
| **비밀번호** | `********` |

> Samba 비밀번호는 Unix 시스템 비밀번호와 **별도** 관리됩니다.

### 9.4 리스닝 포트

| 포트 | 프로토콜 | 용도 |
|------|----------|------|
| 445 | TCP | SMB (Windows 클라이언트 주 포트) |
| 139 | TCP | SMB/NetBIOS (레거시) |
| 137 | UDP | NetBIOS 이름 해석 |
| 138 | UDP | NetBIOS 데이터그램 |

### 9.5 Windows 접속

**탐색기:**
```
\\192.168.219.115
```
사용자명: `joons` / 비밀번호: `********`

**드라이브 연결:**
```cmd
net use Z: \\192.168.219.115\joons /user:joons
```

---

## 10. 부팅 시 자동 실행 설정

AI TOP Atom 부팅 시 Windows PC 연결 상태와 무관하게 vLLM과 Hermes Gateway가 자동으로 실행되고 연결되도록 설정합니다.

### 10.1 vLLM 컨테이너 자동 실행 (Docker restart policy)

Docker 컨테이너의 restart policy를 `unless-stopped`로 설정합니다. Docker daemon이 부팅 시 자동 시작되고, policy가 설정된 컨테이너를 자동으로 실행합니다.

```bash
# restart policy 설정 (부팅 시 자동 실행, 수동 stop 시 제외)
docker update --restart unless-stopped vllm-spark-128gb-qwen38-27b

# 확인
docker inspect vllm-spark-128gb-qwen38-27b --format '{{.HostConfig.RestartPolicy.Name}}'
# 출력: unless-stopped
```

| policy | 동작 |
|--------|------|
| `no` | (기본값) 부팅 시 자동 실행 안 함 |
| `unless-stopped` | 부팅 시 자동 실행, 수동 `docker stop`은 기억 |
| `always` | 부팅 시 자동 실행, 수동 stop도 무시하고 재실행 |

### 10.2 Hermes Gateway 자동 실행 (systemd)

`hermes serve`를 systemd 서비스로 등록하여 부팅 시 자동 실행되도록 합니다.

#### 서비스 파일 생성

`/etc/systemd/system/hermes-serve.service`:

```ini
[Unit]
Description=Hermes Agent Gateway (hermes serve)
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=simple
User=joons
Group=joons
Environment=HOME=/home/joons
Environment=HERMES_HOME=/home/joons/.hermes
Environment=PATH=/home/joons/.local/bin:/home/joons/.hermes/tools/python-3.14.9+20261021-linux-arm64/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/home/joons/.local/bin/hermes serve --host 0.0.0.0 --port 9119
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

#### 등록 및 활성화

```bash
sudo systemctl daemon-reload
sudo systemctl enable hermes-serve   # 부팅 시 자동 시작 등록
sudo systemctl start hermes-serve    # 지금 바로 시작
```

### 10.3 부팅 시 시작 순서

```
부팅
  │
  ├── 1. Docker daemon 시작 (systemd)
  │        └── vllm-spark-128gb-qwen38-27b 컨테이너 자동 실행
  │              (restart policy: unless-stopped)
  │              └── http://0.0.0.0:8000/v1 리스닝
  │
  ├── 2. hermes-serve.service 시작 (systemd)
  │      (After=docker.service network-online.target)
  │      └── http://0.0.0.0:9119 리스닝
  │
  └── 3. Windows PC
         ├── Hermes Desktop → http://192.168.219.115:9119 접속
         └── Cherry Studio → http://192.168.219.115:8000/v1 접속
```

> `After=docker.service network-online.target`로 vLLM 컨테이너와 네트워크 준비 후 Hermes Gateway가 시작되도록 순서를 보장합니다.
> Gateway는 `localhost:8000/v1`로 vLLM을 호출하므로, vLLM이 준비되기 전에 시작되어도 요청 시점에 정상 연결됩니다.

### 10.4 적용 결과

| 구성 요소 | 자동 실행 방식 | 상태 |
|-----------|---------------|------|
| vLLM 컨테이너 | Docker restart policy `unless-stopped` | ✅ |
| Hermes Gateway | systemd `hermes-serve.service` (enabled) | ✅ |
| Samba | systemd `smbd`/`nmbd` (기본 설치, enabled) | ✅ |

### 검증

```bash
# Gateway HTTP 응답 확인 (302 redirect = 정상)
curl -s -o /dev/null -w "%{http_code}" http://localhost:9119/

# Gateway → vLLM 연결 확인
hermes -z "Reply exactly HERMES_OK"

# 서비스 상태
systemctl status hermes-serve
docker ps
```

### 10.5 부팅 지연 진단 및 networkd 비활성화 (2026-12-02)

#### 문제

`systemd-analyze` 결과 부팅 총 **2분 35초** 중 userspace가 **2분 4초**를 차지했고, 그 대부분이 `systemd-networkd-wait-online.service`의 **2분 0초**였습니다.

```
Startup finished in 9.600s (firmware) + 18.182s (loader) + 4.014s (kernel) + 2min 4.147s (userspace) = 2min 35.945s
systemd-networkd-wait-online.service   2min 53ms   ← 원인
NetworkManager-wait-online.service      5.992s
nvidia-persistenced.service             4.686s
```

#### 원인

- GB10의 이더넷 포트 5개(enP7s7, enp1s0f0np0, enp1s0f1np1, enP2p1s0f0np0, enP2p1s0f1np1)는 케이블이 꽂혀 있지 않아 `NO-CARRIER` 상태
- 네트워크는 Wi-Fi(wlP9s9)로만 사용되나, `systemd-networkd`는 이 죽은 포트 5개까지 관리 대상으로 보고 모든 인터페이스가 온라인이 될 때까지 최대 120초 대기
- networkd가 관리하는 인터페이스가 0개가 되면 `wait-online`이 아예 끝나지 않는 systemd 버그까지 겹침 (systemd#25813, systemd#29388)

#### 적용: systemd-networkd 비활성화

Wi-Fi는 NetworkManager가 전담하므로 networkd는 불필요합니다.

```bash
sudo systemctl disable --now systemd-networkd-wait-online.service systemd-networkd.service
# 삭제된 wants 링크:
#   /etc/systemd/system/network-online.target.wants/systemd-networkd-wait-online.service
#   /etc/systemd/system/multi-user.target.wants/systemd-networkd.service
#   /etc/systemd/system/sockets.target.wants/systemd-networkd.socket
sudo systemctl reset-failed systemd-networkd-wait-online.service
```

| 서비스 | 조치 | 상태 |
|--------|------|------|
| systemd-networkd.service | disable --now | ✅ disabled / inactive |
| systemd-networkd-wait-online.service | disable --now | ✅ disabled / inactive |
| NetworkManager.service | (변경 없음) | ✅ Wi-Fi 담당 |
| NetworkManager-wait-online.service | (변경 없음) | ✅ 부팅 시 ~6초 만에 완료 |

#### 검증

```bash
# networkd 관련 서비스 비활성 확인
systemctl is-enabled systemd-networkd.service systemd-networkd-wait-online.service
# disabled / disabled

# Wi-Fi 정상 동작 확인
ip -br address show wlP9s9
# wlP9s9 UP 192.168.219.115/24 fe80::16b3:270f:462d:c9bd/64

# 네트워크 서비스 정상 확인
systemctl status NetworkManager-wait-online.service
```

부팅 지연 요인 제거로 userspace 부팅 시간이 2분 4초 → 약 10~15초 수준으로 단축됩니다 (실측은 다음 부팅 시 확인).

#### 부팅 실측 (2026-12-02 23:56 리부팅)

```
Startup finished in 7.969s (firmware) + 1.972s (loader) + 4.052s (kernel) + 11.351s (userspace) = 25.345s
```

| 구분 | 적용 전 | 적용 후 |
|------|---------|---------|
| 총 부팅 | 2분 35초 | **25초** |
| userspace | 2분 4초 | **11초** |
| networkd-wait-online | 2분 0초 (TIMEOUT) | 없음 (비활성) |

`systemd-analyze blame` 상위: NetworkManager-wait-online(5.98s) → nvidia-persistenced(4.55s) → plymouth-quit-wait(2.62s). 모두 정상 범위.

부팅 후 서비스 상태: `hermes-serve.service` active, vLLM 컨테이너 Up(2분), vLLM health 200, Gateway 302 — 모두 정상.

---

## 11. 유지보수 명령어

### 11.1 Hermes Agent

```bash
# 버전 확인
hermes --version

# 설정 확인
hermes config get model.provider
hermes config get model.base_url
hermes config get model.default

# 연결 테스트
hermes -z "Reply exactly HERMES_OK"

# Gateway 상태 확인
systemctl status hermes-serve

# Gateway 재시작
sudo systemctl restart hermes-serve

# Gateway 중지/시작
sudo systemctl stop hermes-serve
sudo systemctl start hermes-serve

# 부팅 자동 시작 해제/재등록
sudo systemctl disable hermes-serve
sudo systemctl enable hermes-serve

# Gateway 로그
journalctl -u hermes-serve -f
```

### 11.2 vLLM 컨테이너

```bash
# 컨테이너 상태 확인
docker ps

# 로그 확인 (최근 50줄, 실시간)
docker logs --tail 50 --follow vllm-spark-128gb-qwen38-27b

# 컨테이너 중지
docker stop vllm-spark-128gb-qwen38-27b

# 컨테이너 시작
docker start vllm-spark-128gb-qwen38-27b

# 컨테이너 삭제
docker rm vllm-spark-128gb-qwen38-27b
```

### 11.3 Samba 서비스

```bash
# 서비스 상태 확인
systemctl status smbd nmbd

# 서비스 재시작
sudo systemctl restart smbd

# 서비스 시작/중지
sudo systemctl start smbd
sudo systemctl stop smbd

# 공유 상태 확인
sudo smbstatus

# 공유 목록
sudo net rpc share list -U joons
```

### 11.4 Samba 사용자 관리

```bash
# 사용자 목록
sudo pdbedit -L

# 상세 정보
sudo pdbedit -Lv joons

# 비밀번호 변경
sudo smbpasswd -s joons

# 사용자 추가
sudo smbpasswd -a <username>

# 사용자 삭제
sudo smbpasswd -x <username>
```

### 11.5 로그 확인

```bash
# vLLM 컨테이너 로그
docker logs -f vllm-spark-128gb-qwen38-27b

# Samba 로그
sudo tail -f /var/log/samba/log.smbd

# systemd 로그
sudo journalctl -u smbd -f

# vLLM 메트릭
curl http://localhost:8000/metrics
```

### 11.6 설정 검증

```bash
# Samba 설정 검사
sudo testparm -s

# vLLM 모델 확인
curl http://localhost:8000/v1/models

# vLLM 헬스 체크
curl http://localhost:8000/health
```

---

## 12. 구성 타임라인

| 날짜 | 내용 |
|------|------|
| 2026-12-02 | NVIDIA Sync 설치 확인 (Windows PC) |
| 2026-12-02 | vLLM 커스텀 앱 등록 (실행 스크립트 `--host 0.0.0.0` 수정) |
| 2026-12-02 | Docker 확인 (28.5.1, GPU 580.95.05) |
| 2026-12-02 | Hugging Face CLI 설치 확인 및 로그인 |
| 2026-12-02 | `nvidia/Qwen3.8-27B-NVFP4` 모델 다운로드 |
| 2026-12-02 | `z-lab/Qwen3.8-27B-DFlash2` draft 모델 다운로드 |
| 2026-12-02 | vLLM 컨테이너 실행 (`nvcr.io/nvidia/vllm:26.10.pre1-py3`) |
| 2026-12-02 | vLLM API 동작 확인 (localhost:8000) |
| 2026-12-02 | Hermes Agent 설치 (`install.sh`) |
| 2026-12-02 | 로컬 vLLM 연결 (`hermes config set`) |
| 2026-12-02 | 연결 테스트 (`hermes -z "Reply exactly HERMES_OK"`) |
| 2026-12-02 | `hermes serve` 실행 (포트 9119) |
| 2026-12-02 | Windows Hermes Desktop 연결 확인 |
| 2026-12-02 | vLLM 컨테이너 restart policy 설정 (`unless-stopped`) |
| 2026-12-02 | 부팅 지연 진단 (2분 35초) — `systemd-networkd-wait-online`이 죽은 이더넷 포트 5개 대기 중 |
| 2026-12-02 | `systemd-networkd` 비활성화 (Wi-Fi는 NetworkManager 전담) |
| 2026-12-02 | Hermes Gateway systemd 서비스 등록 (`hermes-serve.service`) |
| 2026-12-02 | 부팅 자동 실행 전환 및 검증 |
| 2026-12-02 | Cherry Studio 설치 (Windows) |
| 2026-12-02 | Cherry Studio에서 AI TOP Atom 서버 연결 |
| 2026-12-02 | `nvidia/Qwen3.8-27B-NVFP4` 모델 등록 및 대화 테스트 |
| 2026-12-02 | Samba `[joons]` 공유 설정 추가 |
| 2026-12-02 | Samba 사용자 `joons` 생성 |
| 2026-12-02 | Samba 서비스 재시작 |
| 2026-12-02 | 포트 리스닝 확인 (445, 139, 137, 138, 8000, 9119) |
| 2026-12-02 | 문서 작성 |

---

## 13. 참고 사항

- **NVIDIA Sync**는 SSH 터널을 자동 설정하므로 Windows PC에서 `localhost:8000`으로 vLLM API에 접근할 수 있습니다. (컨테이너는 `--host 127.0.0.1`로 바인딩)
- **스펙추레이티브 디코딩**은 draft 모델 7개 토큰을 예측 후 주 모델로 검증하는 방식으로, 약 31% 승인율을 보입니다.
- **NVFP4 양자화**는 NVIDIA 4-bit floating point 포맷으로, GB10 GPU의 저전력 인퍼런스에 최적화되어 있습니다.
- **Samba**는 `smbclient` 클라이언트 없이도 운영되며, Windows SMB2/3 클라이언트가 445 포트로 직접 접속합니다.
- **부팅 지연**: GB10의 케이블 미접속 이더넷 포트 5개는 `NO-CARRIER` 상태로 networkd가 끝까지 대기하므로, `systemd-networkd`를 비활성화하고 Wi-Fi만 NetworkManager로 관리합니다 (10.5 참조).
- **Hermes Gateway**는 로컬 vLLM을 OpenAI 호환 API로 호출하므로, 클라우드 LLM 비용 없이 로컬에서 에이전트를 운영할 수 있습니다.
- **Samba 비밀번호**는 Unix 시스템 비밀번호와 별도입니다.
- **부팅 시 자동 실행**: vLLM은 Docker restart policy, Hermes Gateway는 systemd로 부팅 시 자동으로 시작됩니다. Windows PC와 무관하게 9119 포트가 항상 열려 있어 Hermes Desktop 접속이 가능합니다.
- SSH 세션에서 수동으로 `hermes serve`를 실행하지 않아도 되며, 실행하면 systemd 서비스와 포트 충돌이 발생합니다.

---

## 14. 참조 문서

| 문서 | URL |
|------|-----|
| Serve LLMs with vLLM on One Device (DGX Spark) | https://build.nvidia.com/spark/vllm/intermediate |
| Qwen3.8 27B Recipe (128GB NVFP4) | https://nvidia.github.io/local-ai-inference-recipes/hardware/dgx-spark/index.html |
| Hermes Agent | https://hermes-agent.nousresearch.com/ |
| Hermes 설치 스크립트 | https://hermes-agent.nousresearch.com/install.sh |
| Cherry Studio | https://cherryai.com/ |
| Cherry Studio GitHub | https://github.com/CherryHQ/cherry-studio |
| vLLM Documentation | https://docs.vllm.ai |
| Samba Documentation | https://www.samba.org/samba/docs/ |
| Hugging Face CLI | https://huggingface.co/docs/huggingface_hub |
