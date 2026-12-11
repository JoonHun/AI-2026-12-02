# hermes-agent 로컬 패치 백업

- 출처: `/home/joons/.hermes/hermes-agent` (v0.23.6, 커밋 `a6d60eda2a`)
- 기록일: 2026-12-11

## 내용
`hermes update`(또는 `git stash`) 시 사라질 수 있는 미커밋 로컬 수정본의 백업.

| 파일 | 상태 |
|---|---|
| `agent/model_metadata.py` | 수정 (+127줄): 웨이크 프록시가 TCP 연결을 받아놓고 Stall시키는 경우 host-wide blackhole로 오인해 프로브를 영구 차단하던 버그 수정. `_endpoint_is_up_now()`(TCP 전용, 바이트 미전송 → 웨이크 없음)로 라이브 리스너 판별 후 blackhole 기록 생략. |
| `tests/agent/test_endpoint_blackhole.py` | 수정 |
| `tests/agent/test_model_metadata_cache.py` | 수정 |
| `tests/agent/test_model_metadata_local_ctx.py` | 수정 |
| `tests/agent/test_cold_endpoint_probe_suppression.py` | 신규 |

배경: 멈춘 vLLM이 컨텍스트 길이 프로브 때문에 ~10분마다 재기동하던 문제(기억록/`01_setup/2026-12-05_model_wake_fixes.md` §5~7 관련).

## 복원 방법
```bash
cd /home/joons/.hermes/hermes-agent
git apply /home/joons/git/AI-2026-12-02/hermes-agent-local-patch/local_changes.patch
# 또는 파일 직접 복사:
# cp -a --parents agent/model_metadata.py tests/agent/test_*.py <위 저장소>/hermes-agent-local-patch/ ./
```

`local_changes.patch`가 정본이고, 폴더 내 파일 사본은 업데이트로 파일이 날아간 경우의 예비.
