# Google Workspace API 설정 — Hermes Agent

> 2026-12-05 12:38 KST

## 1. 구성

Hermes Agent의 `google-workspace` skill을 통해 Google Docs,
Drive, Sheets, Gmail, Calendar API를 사용.

- skill 경로: `/home/joons/.hermes/skills/productivity/google-workspace/`
- setup 스크립트: `scripts/setup.py`
- API 스크립트: `scripts/google_api.py`

## 2. 파일 목록

| 파일 | 경로 | 권한 | 용도 |
|---|---|---|---|
| OAuth Client Secret | `/home/joons/.hermes/google_client_secret.json` | 600 | Google Cloud OAuth 2.0 Desktop app credentials |
| 원본 (다운로드) | `/home/joons/Project/client_secret_555124404360-*.json` | 600 | Google Cloud Console에서 다운로드한 원본 |
| Access Token | `/home/joons/.hermes/google_token.json` | 자동 | 인증 완료 시 생성, auto-refresh |

## 3. 설정 과정

### Step 1: Google Cloud Console — API 활성화

[Google Cloud Console](https://console.cloud.google.com/projectselector2/home/dashboard) 접속:

1. 프로젝트: `ai-project-516803` 선택
2. [API Library](https://console.cloud.google.com/apis/library)에서 Enable:
   - Google Drive API
   - Google Docs API
   - Gmail API
   - Google Calendar API
   - Google Sheets API

### Step 2: OAuth 2.0 Client ID 생성

[Credentials](https://console.cloud.google.com/apis/credentials):

1. "Create Credentials" → "OAuth client ID"
2. Application type: **Desktop app**
3. JSON 파일 다운로드
   - 원본: `/home/joons/Project/client_secret_555124404360-ab9fhutqt56v62ti38168qktt272p110.apps.googleusercontent.com.json`

### Step 3: 테스트 사용자 추가

[Audience](https://console.cloud.google.com/auth/audience):

1. "Test users" → "Add users"
2. 본인 Google 계정 이메일 추가

### Step 4: Hermes에 Client Secret 등록

```bash
cp /home/joons/Project/client_secret_555124404360-*.json \
   /home/joons/.hermes/google_client_secret.json

chmod 600 /home/joons/.hermes/google_client_secret.json
chmod 600 /home/joons/Project/client_secret_555124404360-*.json

python ~/.hermes/skills/productivity/google-workspace/scripts/setup.py \
  --client-secret /home/joons/.hermes/google_client_secret.json
```

### Step 5: OAuth 인증

```bash
# 인증 URL 생성
python ~/.hermes/skills/productivity/google-workspace/scripts/setup.py --auth-url
```

→ 출력된 URL을 브라우저에서 열기 → Google 로그인 → 권한 동의

→ redirect된 `http://localhost:1/?code=...` URL에서 code 추출

```bash
# code로 토큰 교환
python ~/.hermes/skills/productivity/google-workspace/scripts/setup.py \
  --auth-code "4/0Abco6..."
```

→ `OK: Authenticated. Token saved to /home/joons/.hermes/google_token.json`

### Step 6: 확인

```bash
python ~/.hermes/skills/productivity/google-workspace/scripts/setup.py --check
# → AUTHENTICATED: Token valid at /home/joons/.hermes/google_token.json
```

## 4. 사용법

### Shorthand

```bash
GAPI="python ~/.hermes/skills/productivity/google-workspace/scripts/google_api.py"
```

### Docs

```bash
# Docs 생성
$GAPI docs create --title "제목"

# Docs에 텍스트 추가
$GAPI docs append DOC_ID --text "추가 내용"

# Docs 읽기
$GAPI docs get DOC_ID
```

### Drive

```bash
# 파일 업로드
$GAPI drive upload /path/to/file.pdf

# 폴더 생성
$GAPI drive create-folder "Reports"

# 파일 검색
$GAPI drive search "분기 보고서" --max 10

# 파일 다운로드
$GAPI drive download FILE_ID

# 공유
$GAPI drive share FILE_ID --type anyone --role reader
```

### Sheets

```bash
# 스프레드시트 생성
$GAPI sheets create --title "Q4 Budget"

# 읽기
$GAPI sheets get SHEET_ID "Sheet1!A1:D10"

# 쓰기
$GAPI sheets update SHEET_ID "Sheet1!A1:B2" \
  --values '[["Name","Score"],["Alice","95"]]'

# 행 추가
$GAPI sheets append SHEET_ID "Sheet1!A:C" \
  --values '[["new","row","data"]]'
```

### Gmail

```bash
# 검색
$GAPI gmail search "is:unread" --max 10

# 읽기
$GAPI gmail get MESSAGE_ID

# 보내기
$GAPI gmail send --to user@example.com --subject "Hello" --body "내용"
```

### Calendar

```bash
# 목록
$GAPI calendar list

# 이벤트 생성
$GAPI calendar create --summary "회의" \
  --start 2026-12-06T10:00:00+09:00 \
  --end 2026-12-06T11:00:00+09:00
```

## 5. 보안

- `google_client_secret.json`과 원본 모두 `chmod 600` (본인만 접근)
- `google_token.json`은 auto-refresh, 만료 시 재인증 불필요
- access token 유출 시:

```bash
python ~/.hermes/skills/productivity/google-workspace/scripts/setup.py --revoke
```

## 6. 트러블슈팅

| 증상 | 원인 | 해결 |
|---|---|---|
| `NOT_AUTHENTICATED` | 토큰 없음 | Step 5 재진행 |
| `REFRESH_FAILED` | 토큰 만료/거절 | Step 5 재진행 |
| `403: Insufficient Permission` | scope 누락 | `--revoke` 후 Step 5 재진행 |
| `403: Access Not Configured` | API 미활성화 | Step 1에서 API Enable |
| `403: access_denied` | 테스트 사용자 미추가 | Step 3에서 이메일 추가 |
