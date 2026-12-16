# 개발 환경 세팅 가이드 (Windows + Docker Desktop)

이 문서는 **처음부터 끝까지 순서대로** 따라 하면 이 프로젝트를 내 PC의 Docker 컨테이너 안에서 실행할 수 있도록 쓴 가이드입니다.
단계를 건너뛰지 말고 위에서부터 하나씩 진행하세요. 각 단계마다 **기대 결과**와 **막힐 때** 해결법이 있습니다.

패키지는 PC에 직접 설치하지 않고 **Docker 이미지 하나 안에서만** 관리합니다.
필요한 패키지 목록은 [requirements.txt](../requirements.txt)에 있고, 이미지를 만들 때 한 번에 설치됩니다.

## 검증 표시 읽는 법

이 가이드의 명령은 두 종류입니다. 어느 쪽인지 각 명령 옆에 표시했습니다.

| 표시 | 의미 |
| --- | --- |
| ✅ 검증됨 | 작성자가 실제로 실행해서 결과를 확인한 명령입니다. 단, 검증 환경은 **Linux 컨테이너의 Docker (Compose v5.7)** 이고, 같은 `docker compose` 명령이 Windows의 Docker Desktop에서도 똑같이 동작합니다. |
| ✅ Windows 실측 | J의 Windows 노트북(Docker Desktop)에서 실제로 실행해 확인한 단계입니다. |
| ⚠️ 미검증 | Windows에서만 실행할 수 있는 명령(설치, PowerShell, VS Code 화면 조작 등)이라 작성자가 직접 실행해 보지 못했습니다. 공식 문서 기준으로 적었으니, 결과가 다르면 "막힐 때" 항목을 보세요. |

## 목차

1. [사전 준비: 프로그램 설치와 확인](#1-사전-준비-프로그램-설치와-확인)
2. [레포 받기: C:\Claude에 clone하고 브랜치 전환](#2-레포-받기-cclaude에-clone하고-브랜치-전환)
3. [.env 만들기와 API 키 발급](#3-env-만들기와-api-키-발급)
4. [Docker로 실행하기](#4-docker로-실행하기)
5. [VS Code에서 컨테이너 안에서 작업하기](#5-vs-code에서-컨테이너-안에서-작업하기)
6. [자주 나는 문제와 해결](#6-자주-나는-문제와-해결)
7. [git 충돌을 피하는 작업 습관](#7-git-충돌을-피하는-작업-습관)
8. [부록: 프로젝트의 Docker 구성 설명](#8-부록-프로젝트의-docker-구성-설명)

---

## 1. 사전 준비: 프로그램 설치와 확인

필요한 프로그램은 4개입니다: **WSL 2**, **Docker Desktop**, **Git**, **VS Code**.
이미 설치돼 있다면 각 단계의 "확인" 명령만 실행해서 결과가 맞는지 보고 넘어가세요.

> PowerShell 여는 법: 시작 메뉴에서 `PowerShell` 검색 → **Windows PowerShell** 클릭.
> "관리자 권한"이 필요한 단계는 검색 결과에서 **마우스 오른쪽 클릭 → 관리자 권한으로 실행**을 고르세요.

### 1-1. CPU 가상화가 켜져 있는지 확인 ⚠️ 미검증

Docker는 CPU 가상화 기능이 켜져 있어야 동작합니다.

1. `Ctrl + Shift + Esc`로 작업 관리자를 엽니다.
2. **성능** 탭 → **CPU**를 누릅니다.
3. 오른쪽 아래 **가상화: 사용**이라고 나오는지 봅니다.

**기대 결과**: `가상화: 사용`

**막힐 때**: `사용 안 함`이면 BIOS/UEFI에서 켜야 합니다. PC를 재부팅하면서 제조사별 키(보통 `F2`, `Del`, `F10`)를 눌러 BIOS에 들어가고, `Intel Virtualization Technology (VT-x)` 또는 `SVM Mode`(AMD)를 `Enabled`로 바꾼 뒤 저장하고 재부팅합니다. 메뉴 이름은 제조사마다 다르니 "노트북 모델명 + 가상화 켜기"로 검색하세요.

### 1-2. WSL 2 설치와 확인 ⚠️ 미검증

Docker Desktop은 WSL 2(윈도우 안의 리눅스) 위에서 돌아갑니다.

1. **관리자 권한** PowerShell을 엽니다.
2. 아래 명령을 실행합니다.

```powershell
wsl --install
```

3. 설치가 끝나면 **PC를 재부팅**합니다.
4. 재부팅 후 일반 PowerShell에서 확인합니다.

```powershell
wsl --status
wsl --version
```

**기대 결과**: `wsl --status`에 `기본 버전: 2` (영문 Windows는 `Default Version: 2`)가 보입니다. `wsl --version`에 WSL 버전 번호가 나옵니다.

**막힐 때**
- `wsl --install`이 "이미 설치됨"이라고 하면 정상입니다. `wsl --update`로 최신화만 하세요.
- 기본 버전이 1이면: `wsl --set-default-version 2`
- Windows PowerShell 5.1에서 `wsl --status`, `wsl --version` 출력 글자가 깨지거나 글자 사이에 공백이 끼어 보일 수 있습니다. 출력이 UTF-16이라 생기는 표시 문제일 뿐이고 **정상**입니다. (Windows 실측)
- `wsl --version`이 "알 수 없는 옵션"이라고 하면 WSL이 오래된 버전입니다. `wsl --update`를 실행하고 재부팅하세요.
- "가상 머신 플랫폼을 사용하도록 설정하세요" 오류가 나면 1-1(가상화)을 다시 확인하세요.

### 1-3. Docker Desktop 설치와 확인 ⚠️ 미검증 (설치 과정) / ✅ 검증됨 (확인 명령)

1. https://www.docker.com/products/docker-desktop/ 에서 **Docker Desktop for Windows**를 받습니다.
2. 설치 화면에서 **Use WSL 2 instead of Hyper-V** (또는 비슷한 WSL 2 옵션)를 체크한 채로 설치합니다.
3. 설치가 끝나면 재부팅(요청하는 경우)하고 Docker Desktop을 실행합니다. 설치 방식에 따라 실행 파일 위치가 다릅니다. 시작 메뉴에서 `Docker Desktop`을 검색하는 게 가장 쉽습니다.
   - 모든 사용자용 설치: `C:\Program Files\Docker\Docker\Docker Desktop.exe`
   - 사용자 단위 설치: `%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe` (Windows 실측)

   PowerShell에서 사용자 단위 설치본을 실행하려면: ⚠️ 미검증

   ```powershell
   & "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe"
   ```
 처음 실행 때 약관 동의, 로그인(건너뛰어도 됨) 화면이 나옵니다.
4. 화면 왼쪽 아래가 **Engine running** (초록색)이 되고, 작업 표시줄 오른쪽 트레이의 **고래 아이콘**에 마우스를 올렸을 때 `Docker Desktop is running`이 될 때까지 기다립니다. 처음엔 1~2분 걸릴 수 있습니다.
5. 설정 확인: Docker Desktop 오른쪽 위 톱니바퀴(Settings) → **General** → `Use the WSL 2 based engine`이 체크돼 있는지 봅니다.
6. 새 PowerShell을 열고 확인합니다.

```powershell
docker --version
docker compose version
docker info
docker run --rm hello-world
```

**기대 결과**
- `docker --version` → `Docker version 2x.x.x, build ...`
- `docker compose version` → `Docker Compose version v2.24` 이상 (이 프로젝트의 `docker-compose.yml`은 v2.24 이상 문법을 씁니다)
- `docker run --rm hello-world` → `Hello from Docker!` 문구가 나옵니다.

**막힐 때**
- `docker` 명령을 찾을 수 없다고 나오면: PowerShell을 껐다 다시 여세요. 그래도 안 되면 PC를 재부팅하세요.
- `docker info`나 다른 docker 명령이 아래처럼 실패하면 **Docker Desktop이 꺼져 있는 것**입니다. (Windows 실측)

  ```text
  failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine ... The system cannot find the file specified.
  ```

  Docker Desktop을 먼저 켜고, 트레이의 고래 아이콘이 **Running**(화면에선 Engine running)이 될 때까지 기다린 뒤 다시 실행하세요. `error during connect`, `Cannot connect to the Docker daemon`도 같은 원인입니다.
- `docker compose version`이 v2.24보다 낮으면 Docker Desktop을 최신 버전으로 업데이트하세요 (Settings → Software updates).
- Docker Desktop이 "WSL 2 installation is incomplete"라고 하면 1-2로 돌아가 `wsl --update` 후 재부팅하세요.

### 1-4. Git 설치와 확인 ⚠️ 미검증 (설치 과정)

1. https://git-scm.com/download/win 에서 설치 파일을 받아 실행합니다.
2. 설치 옵션은 대부분 기본값으로 둡니다. 단, 아래 두 화면은 확인하세요.
   - **Choosing the default editor**: VS Code를 쓸 거라면 `Use Visual Studio Code as Git's default editor`
   - **Configuring the line ending conversions**: `Checkout Windows-style, commit Unix-style line endings` (기본값)이어도 괜찮습니다. 이 레포에는 `.gitattributes`가 있어서 레포 파일은 LF로 유지됩니다.
3. 새 PowerShell에서 확인하고, 이름과 이메일을 등록합니다 (커밋에 기록됩니다).

```powershell
git --version
git config --global user.name "내 GitHub 아이디"
git config --global user.email "GitHub에 등록한 이메일"
git config --global --list
```

**기대 결과**: `git version 2.x.x.windows.x`가 나오고, `--list`에 방금 넣은 `user.name`, `user.email`이 보입니다.

**막힐 때**: `git`을 찾을 수 없다고 나오면 PowerShell을 다시 여세요. 그래도 안 되면 설치 때 PATH 옵션이 꺼졌을 수 있으니 재설치하면서 `Git from the command line and also from 3rd-party software`를 고르세요.

### 1-5. VS Code 설치와 확장 ⚠️ 미검증

1. https://code.visualstudio.com/ 에서 설치합니다. 설치 중 **PATH에 추가**와 **"Code(으)로 열기" 작업 추가** 옵션을 체크하면 편합니다.
2. VS Code를 열고 왼쪽 막대의 **확장(Extensions, `Ctrl+Shift+X`)**에서 아래를 설치합니다.
   - **Dev Containers** (Microsoft) — 컨테이너 안에서 작업할 때 필요 (5장)
   - **Python** (Microsoft)
   - **Docker** 또는 **Container Tools** (Microsoft) — 선택, 컨테이너 상태를 눈으로 볼 때 편함
3. 확인:

```powershell
code --version
```

**기대 결과**: 버전 번호 3줄이 나옵니다.

**막힐 때**: `code`를 찾을 수 없으면 VS Code에서 `Ctrl+Shift+P` → `Shell Command: Install 'code' command in PATH`를 실행하거나, 재설치하며 PATH 옵션을 체크하세요.

### 1장 끝 체크리스트

- [ ] 작업 관리자에서 `가상화: 사용`
- [ ] `wsl --status`에 기본 버전 2
- [ ] `docker run --rm hello-world`가 `Hello from Docker!`
- [ ] `docker compose version`이 v2.24 이상
- [ ] `git --version`, `code --version`이 나옴

---

## 2. 레포 받기: C:\Claude에 clone하고 브랜치 전환

### 2-1. 작업 폴더 만들기 ⚠️ 미검증 (PowerShell)

```powershell
New-Item -ItemType Directory -Force -Path C:\Claude
cd C:\Claude
```

**기대 결과**: 프롬프트가 `PS C:\Claude>`로 바뀝니다.

> 폴더 이름에 **한글이나 공백이 없는 경로**를 쓰는 게 좋습니다. Docker 볼륨 마운트에서 문제를 줄여 줍니다. `C:\Claude`는 이 조건을 만족합니다.

### 2-2. clone하기

두 방법 중 하나를 고르세요.

**방법 A: PowerShell로** ⚠️ 미검증 (Windows) / 같은 git 명령은 ✅ 검증됨

```powershell
cd C:\Claude
git clone https://github.com/jye-1123/coin-feed-assistant.git
cd coin-feed-assistant
code .
```

**방법 B: VS Code 화면으로** ⚠️ 미검증

1. VS Code에서 `Ctrl+Shift+P` → `Git: Clone` 입력 후 선택
2. 주소에 `https://github.com/jye-1123/coin-feed-assistant.git` 입력
3. 저장 위치로 `C:\Claude` 선택
4. "복제한 리포지토리를 여시겠습니까?" → **열기**

**기대 결과**: `C:\Claude\coin-feed-assistant` 폴더가 생기고, VS Code 왼쪽 탐색기에 `app`, `docs`, `README.md` 등이 보입니다.

**막힐 때**
- 처음 GitHub에 접근하면 로그인 창이 뜰 수 있습니다. 브라우저에서 GitHub 로그인 후 승인하세요.
- `destination path 'coin-feed-assistant' already exists` → 이미 받아 둔 폴더가 있습니다. 그 폴더로 들어가서 `git pull`을 하거나, 폴더를 지우고 다시 clone하세요.

### 2-3. 브랜치 전환

지금 Docker 설정은 PR 브랜치 `claude/project-thread-mg2yis`에 있습니다. **PR이 main에 머지되기 전**에는 이 브랜치를, **머지된 후**에는 `main`을 씁니다.

```powershell
cd C:\Claude\coin-feed-assistant
git fetch origin
git branch -a
```

**머지 전** ✅ 검증됨 (git 명령)

```powershell
git switch claude/project-thread-mg2yis
git pull
```

**머지 후** ✅ 검증됨 (git 명령)

```powershell
git switch main
git pull
```

확인:

```powershell
git status
dir
```

**기대 결과**: `git status` 첫 줄이 `On branch claude/project-thread-mg2yis` (또는 `main`), `Your branch is up to date`이고, `dir` 결과에 `Dockerfile`, `docker-compose.yml`이 보입니다.

**막힐 때**
- `git switch`가 없다는 오류 → Git이 오래된 버전입니다. `git checkout claude/project-thread-mg2yis`를 대신 쓰세요.
- `invalid reference` → `git fetch origin`을 먼저 했는지 확인하세요. PR이 이미 머지되고 브랜치가 삭제됐다면 `main`을 쓰면 됩니다.
- `Your local changes would be overwritten` → 수정한 파일이 있습니다. 7장의 `git stash`를 보세요.

VS Code에서는 왼쪽 아래 상태 표시줄의 브랜치 이름을 눌러서 전환할 수도 있습니다. ⚠️ 미검증

---

## 3. .env 만들기와 API 키 발급

### 3-1. .env 파일 만들기 ⚠️ 미검증 (PowerShell)

`.env`는 **비밀값(API 키)을 넣는 파일**입니다. 레포에는 빈 양식인 `.env.example`만 있고, 이걸 복사해서 씁니다.

```powershell
cd C:\Claude\coin-feed-assistant
Copy-Item .env.example .env
notepad .env
```

**기대 결과**: 메모장에 아래와 비슷한 내용이 열립니다.

```text
FLASK_DEBUG=1
LLM_PROVIDER=gemini
GOOGLE_API_KEY=
ANTHROPIC_API_KEY=
EMBEDDING_MODEL=gemini-embedding-2
...
```

`=` 뒤에 값을 붙여서 씁니다. **따옴표와 공백 없이** 씁니다.

```text
GOOGLE_API_KEY=AIza로시작하는키값
```

저장할 때 메모장에서 **인코딩은 UTF-8**인지 확인하세요 (메모장 저장 창 아래쪽).

> 지금 단계(Day 0~1)에서는 키가 없어도 앱이 실행됩니다. LLM을 쓰는 Day 2부터 키가 필요합니다.
> `.env` 파일이 아예 없어도 `docker compose up`은 실행됩니다 (✅ 검증됨). 다만 키가 필요한 기능은 동작하지 않습니다.

### 3-2. API 키 발급처 ⚠️ 미검증 (외부 사이트 화면은 바뀔 수 있음)

| 변수 | 어디서 | 비고 |
| --- | --- | --- |
| `GOOGLE_API_KEY` | Google AI Studio: https://aistudio.google.com/apikey | Gemini 무료 등급으로 시작. Google 계정 로그인 → **Create API key** |
| `ANTHROPIC_API_KEY` | Anthropic Console: https://console.anthropic.com/ | Claude로 바꿀 때만 필요. 유료 크레딧 필요 |

무료 등급의 호출 한도와 조건은 자주 바뀝니다. 발급할 때 각 사이트의 현재 안내를 확인하세요.

### 3-3. 키를 지키는 규칙 (중요)

이 레포는 **공개(public)** 레포입니다. 키가 한 번이라도 GitHub에 올라가면 누구나 볼 수 있고, 자동으로 수집돼 악용될 수 있습니다.

1. `.env`는 `.gitignore`에 들어 있어서 기본적으로 커밋되지 않습니다. 이 줄을 지우지 마세요.
2. 키를 코드(`.py`), 문서(`.md`), `.env.example`에 **절대 직접 쓰지 마세요**.
3. 커밋 전에 매번 확인합니다 (7장 참고).

```powershell
git status
```

**기대 결과**: 목록에 `.env`가 **나오지 않아야** 합니다. ✅ 검증됨 (`.gitignore` 동작)

4. 만약 키를 실수로 커밋/푸시했다면: **즉시 발급처에서 그 키를 삭제(폐기)하고 새로 발급**하세요. 커밋을 지우는 것만으로는 부족합니다 (이미 복사됐을 수 있음).

---

## 4. Docker로 실행하기

모든 명령은 레포 폴더(`C:\Claude\coin-feed-assistant`)에서 실행합니다. Docker Desktop이 **Engine running** 상태여야 합니다.

### 4-1. 처음 빌드하고 실행 ✅ 검증됨 · ✅ Windows 실측

```powershell
cd C:\Claude\coin-feed-assistant
docker compose up --build
```

무슨 일이 일어나나:
1. `python:3.12-slim` 이미지를 받습니다 (처음 한 번).
2. `requirements.txt`의 패키지를 이미지 안에 설치합니다. **처음엔 몇 분 걸립니다** (Chroma 등이 큼).
3. 컨테이너 `coin-feed-web`을 띄우고 Flask 서버를 5000번 포트로 실행합니다.

**기대 결과**: 마지막 부분에 아래와 비슷한 로그가 나오고 멈춰 있습니다 (서버가 계속 실행 중인 상태).

```text
coin-feed-web  |  * Running on all addresses (0.0.0.0)
coin-feed-web  |  * Running on http://127.0.0.1:5000
coin-feed-web  |  * Debugger is active!
```

**막힐 때**: 6장을 보세요. 특히 Docker Desktop이 꺼진 경우(6-9), 포트 충돌(6-1), 빌드 중 SSL 오류(6-6).

### 4-2. 접속 확인 ✅ 검증됨 · ✅ Windows 실측 (응답 200)

브라우저에서 http://localhost:5000 을 엽니다.

**기대 결과**: "코인 피드 도우미" 화면에 **오늘의 시장 분위기** 게이지, 시세 줄, 뉴스 카드가 보이고, 오른쪽 아래 **AI 도우미** 버튼을 누르면 채팅 팝업이 열립니다. 맨 아래에 "투자 조언이 아닙니다" 문구가 있습니다.

API 확인 (PowerShell 새 창): ⚠️ 미검증 (PowerShell 명령) / 같은 요청은 ✅ 검증됨

```powershell
Invoke-RestMethod http://localhost:5000/api/posts | Select-Object -First 2
```

### 4-3. 테스트 실행 ✅ 검증됨

서버를 띄운 터미널은 그대로 두고, **새 PowerShell 창**에서:

```powershell
cd C:\Claude\coin-feed-assistant
docker compose exec web pytest
```

**기대 결과**: `22 passed` (Day 1 기준, 테스트가 늘어나면 숫자도 늘어남)

### 4-4. 중지, 재시작, 백그라운드 실행 ✅ 검증됨

| 하고 싶은 것 | 명령 |
| --- | --- |
| 실행 중인 화면에서 중지 | 서버 터미널에서 `Ctrl + C` |
| 백그라운드로 실행 (터미널을 안 붙잡음) | `docker compose up -d` |
| 지금 상태 보기 | `docker compose ps` |
| 중지하고 컨테이너 삭제 (데이터 볼륨은 남음) | `docker compose down` |
| 재시작 | `docker compose restart` |
| 두 번째부터 실행 (빌드 생략) | `docker compose up` |

**기대 결과**: `docker compose ps`에 `coin-feed-web`이 `Up` 상태(또는 `running`)로 보입니다.

### 4-5. 로그 보기 ✅ 검증됨

```powershell
docker compose logs web            # 지금까지 로그
docker compose logs -f web         # 실시간으로 계속 보기 (끝내려면 Ctrl + C)
docker compose logs --tail 50 web  # 마지막 50줄만
```

### 4-6. 컨테이너 안에서 명령 실행 ✅ 검증됨

```powershell
docker compose exec web python     # 파이썬 대화형 (LLM 호출 실험 등). 끝내기: exit()
docker compose exec web bash       # 컨테이너 셸. 끝내기: exit
docker compose exec web pip list   # 설치된 패키지 확인
```

### 4-7. 코드 수정이 반영되는 방식

- PC의 레포 폴더가 컨테이너의 `/app`에 **연결(마운트)** 돼 있습니다. VS Code에서 `.py`, `.html`, `.css` 파일을 저장하면 컨테이너에도 바로 반영됩니다.
- Flask debug 모드라서 `.py`를 저장하면 서버가 자동 재시작합니다. 브라우저 새로고침만 하면 됩니다.
- **`requirements.txt`를 바꿨을 때만** 이미지를 다시 빌드해야 합니다 (4-8).

### 4-8. 이미지 다시 빌드 ✅ 검증됨

패키지를 추가/변경했을 때:

```powershell
docker compose build
docker compose up
```

또는 한 번에 `docker compose up --build`.

캐시 없이 처음부터 다시 빌드 (이상하게 꼬였을 때):

```powershell
docker compose build --no-cache
```

### 4-9. DB와 뉴스 수집 ✅ 수동 수집 검증됨 (12-12) · ⚠️ 30분 자동 수집은 미검증

게시글·댓글·반응은 SQLite 파일(컨테이너 안 `/data/db/coin_feed.db`, `db-data` 볼륨)에 저장됩니다.

- **처음 실행하면 DB가 비어 있습니다**: 앱은 테이블만 만들고 게시글은 넣지 않습니다. 홈에 "아직 게시글이 없습니다"가 보이면 정상입니다.
- **실제 뉴스 수집** (RSS → DB 저장 → Chroma 색인):

```powershell
docker compose exec web python -m collector.run
```

**기대 결과** (숫자는 그때그때 다름): 피드별 건수 로그 다음에 `수집 60건 → 새 글 60, 중복 0, 피드 실패 0 | 색인: 추가 60, ...`
다시 실행하면 `새 글 0, 중복 60`처럼 중복이 걸러지고, 색인은 `건너뜀`이 늘어납니다 (임베딩 API 호출 0).

- 색인 없이 수집만: `python -m collector.run --no-index` / 키 없이 연습: `--fake`
- 기록은 `logs/collector.log`에도 남습니다.
- **30분 자동 수집**: `docker compose up -d`를 하면 `web`과 함께 `collector` 컨테이너도 뜹니다. 뜨자마자 한 번 수집하고, 그 뒤 30분마다 수집 → 호재/악재 분류 → 색인을 합니다. 아래 명령은 모두 VS Code 터미널에서 실행합니다.

```powershell
docker compose ps                      # web, collector 둘 다 running 인지
docker compose logs -f collector       # 회차 기록 실시간 보기 (Ctrl+C로 나가기. 컨테이너는 계속 돎)
docker compose stop collector          # 자동 수집 잠시 멈춤 (다시: docker compose start collector)
```

  **기대 결과**: 로그에 `수집 스케줄러 시작: 30분 간격` 다음 `회차 끝: 수집 …건 → 새 글 …, … | 감성: 분류 …건 … | 색인: …`. 간격은 `docker-compose.yml`의 `COLLECT_INTERVAL_MINUTES`로 바꿉니다 (최소 10분).
  PC가 절전에 들어가면 그동안은 수집하지 않고, 깨어난 뒤 밀린 회차를 한 번만 실행합니다.
- **작성한 글과 댓글은 남습니다**: `docker compose down` 후 다시 `up`해도 그대로입니다 (볼륨에 저장).

- **테이블 구조(스키마)가 바뀌는 업데이트를 받았을 때**: 컬럼 "추가"는 앱이 시작할 때 `db/upgrade.py`가 자동으로 해 줍니다 (데이터 유지). 이름 변경·삭제 같은 다른 변경은 4-10의 `docker compose down -v`로 볼륨을 지우고 다시 `up`해야 합니다. 그런 PR에는 그렇게 적어 둡니다.

### 4-10. 데이터 볼륨 초기화 ✅ 검증됨

SQLite DB와 Chroma 벡터 저장소는 Docker 볼륨(`db-data`, `chroma-data`)에 저장되어, 컨테이너를 지워도 남습니다.
**모두 지우고 처음부터** 시작하고 싶을 때만:

```powershell
docker compose down -v
```

> ⚠️ `-v`는 DB와 임베딩 데이터를 **영구 삭제**합니다. 수집한 뉴스와 임베딩은 다시 만들어야 합니다 (`python -m collector.run`) (임베딩은 API 호출 비용/한도를 씁니다).

볼륨 목록 확인:

```powershell
docker volume ls
```

**기대 결과**: `coin-feed-assistant_db-data`, `coin-feed-assistant_chroma-data`가 보입니다 (한 번이라도 `up`한 뒤).

---

## 5. VS Code에서 컨테이너 안에서 작업하기

PC에는 Python 패키지가 없으므로, VS Code가 import를 못 찾는다고 빨간 줄을 표시할 수 있습니다. 컨테이너 안의 Python을 VS Code가 쓰게 하는 방법이 두 가지 있습니다.

### 방법 A: Dev Containers 확장 (추천) ⚠️ 미검증

이 레포에는 `.devcontainer/devcontainer.json`이 있어서 VS Code가 `docker-compose.yml`의 `web` 서비스 안으로 들어갈 수 있습니다.

1. 1-5에서 **Dev Containers** 확장을 설치했는지 확인합니다.
2. 다른 터미널에서 `docker compose up`이 돌고 있다면 `Ctrl + C`로 끄고 `docker compose down`을 합니다 (VS Code가 직접 띄웁니다).
3. VS Code로 `C:\Claude\coin-feed-assistant`를 엽니다.
4. `Ctrl+Shift+P` → `Dev Containers: Reopen in Container` 선택
5. 처음엔 빌드 때문에 몇 분 걸립니다. 오른쪽 아래 진행 상황을 기다립니다.

**기대 결과**
- 왼쪽 아래 초록/파란 표시줄에 `Dev Container: coin-feed-assistant`가 보입니다.
- VS Code 터미널(`` Ctrl+` ``)이 컨테이너 안의 셸이고, 경로가 `/app`입니다. 여기서 `pytest`, `python`을 바로 쓸 수 있습니다.
- Flask 서버도 함께 떠 있어서 http://localhost:5000 이 열립니다.
- Python 확장이 컨테이너 안 패키지를 인식해서 import 빨간 줄이 사라집니다. (안 사라지면 `Ctrl+Shift+P` → `Python: Select Interpreter` → `/usr/local/bin/python` 선택)

돌아가기: `Ctrl+Shift+P` → `Dev Containers: Reopen Folder Locally`. 창을 닫으면 컨테이너도 멈춥니다 (`shutdownAction: stopCompose`).

**막힐 때**
- "Docker is not running" → Docker Desktop을 켜세요.
- `port is already allocated` → 다른 터미널의 `docker compose up`이 아직 돌고 있습니다. `docker compose down` 후 다시 시도하세요.
- git 커밋은 컨테이너 안 터미널보다 **PC 쪽(Reopen Folder Locally 상태 또는 PowerShell)**에서 하는 걸 권장합니다. 컨테이너 안에는 git 사용자 설정이 없을 수 있습니다.

### 방법 B: 터미널로 docker exec ✅ 검증됨

Dev Containers를 쓰지 않는다면, 코드는 PC의 VS Code에서 편집하고 실행/테스트만 컨테이너에서 합니다.

```powershell
docker compose up -d
docker compose exec web pytest
docker compose exec web python
docker compose exec web bash
```

이 경우 VS Code의 import 빨간 줄은 무시해도 실행에는 문제가 없습니다.

---

## 6. 자주 나는 문제와 해결

### 6-1. 포트 5000이 이미 사용 중

**증상**: `Bind for 0.0.0.0:5000 failed: port is already allocated` 또는 `ports are not available`

**원인**: 다른 프로그램(다른 Flask 서버, 이전 컨테이너 등)이 5000번을 쓰고 있습니다.

**해결**
1. 이전 컨테이너가 남았는지 확인하고 끕니다. ✅ 검증됨

```powershell
docker compose down
docker ps
```

2. 어떤 프로그램이 쓰는지 확인합니다. ⚠️ 미검증

```powershell
netstat -ano | findstr :5000
```

마지막 숫자(PID)로 작업 관리자 **세부 정보** 탭에서 프로그램을 찾아 종료합니다.

3. 그래도 안 되면 포트를 바꿉니다. `docker-compose.yml`에서

```yaml
    ports:
      - "5001:5000"
```

로 바꾸고 http://localhost:5001 로 접속합니다. 이 변경은 **커밋하지 마세요** (내 PC에서만 필요한 변경).

### 6-2. 줄바꿈(CRLF) 문제

**증상**: 컨테이너 안에서 스크립트 실행 시 `/bin/sh^M: bad interpreter`, `$'\r': command not found`

**원인**: Windows는 줄 끝을 `CRLF`, 리눅스(컨테이너)는 `LF`로 씁니다.

**해결**
- 이 레포에는 `.gitattributes`(`* text=auto eol=lf`)가 있어서 clone하면 LF로 받아집니다. ✅ 검증됨 (파일 존재)
- VS Code 오른쪽 아래 상태 표시줄에 `CRLF`라고 보이면 눌러서 `LF`로 바꾸고 저장합니다. ⚠️ 미검증
- 새 파일도 LF로 만들어지게 VS Code 설정(`Ctrl+,`)에서 `files.eol`을 `\n`으로 설정합니다. ⚠️ 미검증
- 이미 CRLF로 받아진 파일을 고치려면 (수정 중인 파일이 없을 때만): ⚠️ 미검증

```powershell
git rm --cached -r .
git reset --hard
```

### 6-3. 볼륨 마운트가 안 되거나 수정이 반영되지 않음

**증상**: 코드를 고쳐도 화면이 안 바뀜, `/app`이 비어 있음, `Mounts denied`, `file not found`

**해결** ⚠️ 미검증
1. 경로에 한글/공백이 없는지 확인합니다 (`C:\Claude\coin-feed-assistant` 권장).
2. Docker Desktop → Settings → **Resources → File sharing** (WSL 2 백엔드에서는 이 메뉴가 없을 수 있음, 그 경우 정상)에서 `C:\` 접근이 허용돼 있는지 확인합니다.
3. 서버가 자동 재시작되지 않으면: `docker compose restart`
4. Windows 폴더(`C:\...`)를 마운트하면 파일 변경 감지가 늦을 수 있습니다. 계속 불편하면 레포를 WSL 안(예: `\\wsl$\Ubuntu\home\사용자\coin-feed-assistant`)에 clone하는 방법이 있습니다. 이 경우 경로가 이 가이드와 달라집니다.

### 6-4. 가상화가 꺼져 있음

**증상**: Docker Desktop이 시작되지 않음, `Virtualization support not detected`, `WSL 2 requires virtualization`

**해결**: 1-1을 다시 보고 BIOS에서 가상화를 켭니다. Windows 기능에서 **Virtual Machine Platform(가상 머신 플랫폼)**이 켜져 있는지도 확인합니다 (시작 메뉴 → "Windows 기능 켜기/끄기"). ⚠️ 미검증

### 6-5. 빌드 캐시 때문에 이상하게 동작

**증상**: `requirements.txt`를 바꿨는데 패키지가 안 바뀜, 빌드가 예전 상태로 남음

**해결** ✅ 검증됨

```powershell
docker compose build --no-cache
docker compose up
```

디스크가 부족할 때 쓰지 않는 이미지/캐시 정리 (다른 프로젝트 이미지도 지울 수 있으니 확인 후 실행): ✅ 검증됨 (명령 자체)

```powershell
docker image prune
docker builder prune
```

### 6-6. 빌드 중 SSL / 인증서 오류

**증상**: `pip install` 단계에서 `CERTIFICATE_VERIFY_FAILED`, `self-signed certificate in certificate chain`

**원인**: 회사/학교 네트워크의 보안 프록시가 인증서를 바꿔치기하는 환경입니다. 작성자 검증 환경에서도 이 오류가 났고, 프록시 CA 인증서를 빌드에 넣어서 해결했습니다. ✅ 검증됨 (원인과 해결 방식)

**해결**
- 가장 쉬움: 집 네트워크나 휴대폰 핫스팟에서 빌드합니다. 한 번 빌드되면 이미지가 남아서 다른 네트워크에서도 실행됩니다.
- 네트워크 관리자에게 CA 인증서를 받아 이미지에 추가해야 하는 경우는 그때 따로 설정합니다.

### 6-7. `.env`를 바꿨는데 반영되지 않음

**원인**: 환경 변수는 컨테이너가 **시작될 때** 들어갑니다.

**해결** ✅ 검증됨

```powershell
docker compose down
docker compose up
```

(`restart`만으로는 `.env` 변경이 반영되지 않을 수 있습니다.)

### 6-8. Docker Desktop 메모리 부족 / PC가 느려짐

**해결** ⚠️ 미검증: WSL 2 백엔드에서는 사용자 폴더의 `.wslconfig` 파일로 메모리 한도를 정합니다. 쓰지 않을 땐 `docker compose down`으로 컨테이너를 끄고, Docker Desktop도 종료하세요.

### 6-9. docker 명령이 `npipe:////./pipe/dockerDesktopLinuxEngine` 오류로 실패 (Windows 실측)

**증상**: `docker info`, `docker compose up` 등이 아래 메시지로 실패

```text
failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine ... The system cannot find the file specified.
```

**원인**: Docker Desktop이 실행 중이 아닙니다 (또는 아직 시작 중).

**해결**
1. 시작 메뉴에서 `Docker Desktop`을 실행합니다 (위치는 1-3 참고).
2. 트레이의 고래 아이콘이 **Running**이 될 때까지 기다립니다.
3. `docker info`를 다시 실행해서 `Server:` 항목이 오류 없이 나오는지 확인합니다.
4. 매번 켜기 번거로우면 Docker Desktop → Settings → General → `Start Docker Desktop when you sign in to your computer`를 켭니다. ⚠️ 미검증

---

## 7. git 충돌을 피하는 작업 습관

### 7-1. 작업 시작 전에 항상 최신 받기 ✅ 검증됨 (git 명령)

```powershell
cd C:\Claude\coin-feed-assistant
git status          # 수정 중인 파일이 없는지 먼저 확인
git switch main
git pull
```

### 7-2. 브랜치 규칙

- `main`에 직접 커밋하지 않습니다. 작업마다 브랜치를 만듭니다.
- 이름 규칙: `작업종류/짧은설명` (영어, 소문자, 하이픈)
  - 기능: `feat/day1-board-api`
  - 수정: `fix/chat-popup-close`
  - 문서: `docs/setup-guide`
- `claude/...` 브랜치는 Claude가 작업하는 브랜치입니다. 직접 커밋하지 말고, 수정 요청은 PR 코멘트나 대화로 해주세요. 같은 브랜치를 두 사람이 동시에 고치면 충돌이 납니다.

```powershell
git switch main
git pull
git switch -c feat/day1-board-api
```

### 7-3. 커밋 전 확인 순서 ✅ 검증됨 (git 명령)

```powershell
git status                 # 1) 바뀐 파일 목록. .env가 없어야 함
git diff                   # 2) 바뀐 내용 확인 (q로 나가기)
git add 파일이름            # 3) 필요한 파일만 추가 (git add . 는 신중하게)
git status                 # 4) 다시 확인: .env, *.db, chroma/ 가 없어야 함
git commit -m "Add board list API"
git push -u origin feat/day1-board-api
```

커밋 메시지는 영어로, 무엇을 했는지 동사로 시작합니다.

### 7-4. 다른 사람(또는 Claude)이 main을 바꿨을 때 ⚠️ 상황에 따라 다름

내 브랜치 작업 중에 main이 바뀌었다면:

```powershell
git switch main
git pull
git switch feat/day1-board-api
git merge main
```

충돌이 나면 VS Code가 충돌 파일을 표시합니다. 파일을 열어 `Accept Current` / `Accept Incoming` / `Accept Both` 중 맞는 것을 고르고 저장한 뒤:

```powershell
git add 충돌난파일
git commit
```

### 7-5. 수정 중인데 브랜치를 바꿔야 할 때 ✅ 검증됨 (git 명령)

```powershell
git stash          # 수정 내용을 임시 보관
git switch main
git pull
git switch 원래브랜치
git stash pop      # 보관한 수정 내용 되돌리기
```

### 7-6. 하지 말 것

- `git push --force` (다른 사람의 작업을 지울 수 있음)
- `.env`, `*.db`, `chroma/` 커밋
- `docs/assignment.md`(과제 원문) 수정
- 내 PC에서만 필요한 변경(포트 번호 등) 커밋

---

## 8. 부록: 프로젝트의 Docker 구성 설명

| 파일 | 내용 |
| --- | --- |
| `Dockerfile` | `python:3.12-slim`에 `requirements.txt`를 설치합니다. 코드보다 의존성을 먼저 복사해서, 코드만 바뀌면 패키지 설치를 다시 하지 않습니다 (빌드 캐시) |
| `docker-compose.yml` | 서비스 `web` 하나. 포트 `5000:5000`, `.env` 주입(없어도 실행됨), 소스 폴더 마운트(`.:/app`), 데이터 볼륨 2개 |
| `.dockerignore` | `.env`, `*.db`, `chroma/`, `.venv` 등을 이미지에서 뺍니다. 그래서 **키가 이미지에 들어가지 않습니다** ✅ 검증됨 (이미지 안에 `.env` 없음 확인) |
| `.devcontainer/devcontainer.json` | VS Code Dev Containers가 `web` 서비스 안에서 작업하도록 하는 설정 |
| `.gitattributes` | 줄바꿈을 LF로 고정 |

| 볼륨 | 컨테이너 경로 | 내용 |
| --- | --- | --- |
| `db-data` | `/data/db` | SQLite 파일 (`DATABASE_PATH=/data/db/coin_feed.db`) |
| `chroma-data` | `/data/chroma` | Chroma 벡터 저장소 (`CHROMA_PATH=/data/chroma`) |

### 작성자가 검증한 내용 요약

검증 환경: Linux, Docker Engine + Docker Compose v5.7.1

- `docker compose config` 문법 검사 통과
- `docker compose up --build`로 이미지 빌드 및 실행 (검증 환경 네트워크 때문에 빌드 시 프록시 인증서만 추가, 6-6 참고)
- http://localhost:5000 응답 200
- `docker compose exec web pytest` → 22 passed (Day 1 기준)
- 컨테이너 안에서 `google.genai`, `chromadb`, `mcp`, `feedparser`, `apscheduler`, `requests` import 성공
- 컨테이너 환경 변수 `DATABASE_PATH=/data/db/coin_feed.db`, `/data/db`, `/data/chroma` 볼륨 존재 확인
- 레포 폴더에 `.env`가 있는 상태로 빌드해도 이미지 안에 `.env` 없음 확인
- `.env`의 값이 실행할 때 컨테이너 환경 변수로 주입됨 확인
- `docker compose down` 후 다시 `up`해도 작성한 글 유지 확인 (당시엔 자동 시드 33개가 있었으나 이후 제거되고 수집기로 대체)
- `docker compose ps`, `restart`, `logs --tail`, `exec web bash`, `exec web pip list`, `docker volume ls` 동작 확인
- `docker compose down -v`로 정리

Windows 실측 (J의 노트북, Docker Desktop): `docker compose up --build`로 빌드 성공, http://localhost:5000 응답 200. 사용자 단위 설치 경로, Docker Desktop이 꺼져 있을 때의 오류 메시지, PowerShell 5.1의 `wsl` 출력 깨짐도 실측으로 반영했습니다.

그 밖의 Windows 설치 과정, PowerShell 전용 명령, VS Code 화면 조작, Dev Containers는 아직 검증하지 못했습니다 (⚠️ 표시).
