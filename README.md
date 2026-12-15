# 🥔 감자밭 협업 AI 매니저
다정다감(다정한 다섯 감자들, five-kind-potatoes) 팀의 협업 도우미예요. GitHub 기록과 감자밭 회고를 함께 읽고, 협업이 잘 굴러가도록 조언과 리포트를 줘요.

개발 계획과 설계는 [docs/development-plan.md](docs/development-plan.md)에 있어요.

## 기술 스택
HTML/CSS/JavaScript · Flask · MongoDB · OpenAI 임베딩 API

## 시작하기

### 1. 준비물
- Python 3.10 이상
- MongoDB

Mac에서는 Homebrew로 MongoDB를 설치하고 실행할 수 있어요.
```bash
brew tap mongodb/brew
brew install mongodb-community
brew services start mongodb-community
```

### 2. 프로젝트 세팅
```bash
git clone https://github.com/five-kind-potatoes/ai-board-assistant.git
cd ai-board-assistant

python3 -m venv .venv          # 가상환경 만들기
source .venv/bin/activate      # 가상환경 켜기 (프롬프트 앞에 (.venv)가 붙어요)
pip install -r requirements.txt

cp .env.example .env           # 환경 변수 파일 만들기
```

### 3. 실행
```bash
source .venv/bin/activate
python app.py
```
브라우저에서 http://127.0.0.1:5001 을 열어요.

처음 실행하면 팀원 감자 5명(Hailey, Lee, Brian, Jay, Ron)이 자동으로 심어져요. 오른쪽 위에서 "나는 OO"를 고르고, **설정**에서 프로젝트 주제와 발표일을 입력하세요.

> macOS에서는 5000번 포트를 AirPlay가 쓰고 있어서 5001번 포트를 써요.

### VS Code 팁
`Cmd+Shift+P` → **Python: Select Interpreter**에서 `.venv`를 고르면 import 경고가 사라져요.

## 코드 구조
요청은 **routes → services → repositories → MongoDB** 순서로 흘러요.
- **routes/**: 요청을 읽고 검사한 뒤, 결과를 JSON으로 돌려줘요. DB를 직접 건드리지 않아요.
- **services/**: 쿼리 하나로 끝나지 않는 규칙을 모아요. 단순 조회는 routes에서 repositories를 바로 불러도 돼요.
- **repositories/**: MongoDB 쿼리만 있어요. Flask를 모르는 순수 함수라서 AI 에이전트 도구나 테스트에서도 그대로 써요.

## 환경 변수 (`.env`)
| 이름 | 설명 | 기본값 |
|---|---|---|
| `MONGO_URI` | MongoDB 주소 | `mongodb://localhost:27017` |
| `MONGO_DB` | 사용할 DB 이름 | `potato_field` |
| `OPENAI_API_KEY` | OpenAI API 키 (7단계 RAG부터) | 없음 |
| `OPENAI_CHAT_MODEL` | 답변에 쓸 모델 | 없음 |
| `OPENAI_EMBED_MODEL` | 임베딩에 쓸 모델 | 없음 |
| `POTATO_MEMBER` | MCP 서버를 쓰는 팀원 이름 (MCP 클라이언트 설정에 넣어요) | 없음 |
| `POTATO_BASE_URL` | MCP 검색 결과의 링크 앞에 붙일 주소 | `http://localhost:5001` |

`.env`에는 API 키 같은 비밀 값이 들어가요. GitHub에 올라가지 않도록 `.gitignore`에 넣어 뒀으니 커밋하지 마세요.

## MCP 서버
감자밭 기능을 AI가 부를 수 있는 tool로 내놓는 MCP 서버예요 (`mcp_server.py`). Claude Desktop 같은 MCP 클라이언트에 연결하면 "오늘 할 일 알려 줘", "로그인 방식 뭐로 정했지?" 같은 요청을 감자밭 tool로 처리해요.

| tool | 하는 일 | 읽기/쓰기 |
|---|---|---|
| `get_my_todos` | 내 할 일 목록 (날짜를 비우면 오늘) | 읽기 |
| `add_todo` | 오늘 할 일 더하기 | 쓰기 |
| `set_todo_done` | 오늘 할 일 체크·해제 (번호와 텍스트가 둘 다 맞을 때만) | 쓰기 |
| `get_current_sprint` | 이번 스프린트 기간, 목표, 메모, 역할, 지난 스프린트의 Try | 읽기 |
| `search_records` | 팀 기록(회고 글, 댓글, 팀 회고, 코어타임) 검색 (7단계 RAG) | 읽기 |

- **"나"는 `POTATO_MEMBER`로 정해요.** tool 입력으로 팀원을 받지 않아서 남의 할 일은 보거나 고칠 수 없어요
- **실패하면** `[코드] 안내 문장`을 돌려줘요: `NO_MEMBER`, `INVALID_INPUT`, `NOT_FOUND`, `CONFLICT`, `AI_UNAVAILABLE`, `INTERNAL`
- **모든 호출**(성공, 실패)은 MongoDB `tool_logs`에 남아요
- 확인용 노트북: `notebooks/mcp.ipynb`

### Claude Desktop에 연결하기
설정 파일 `~/Library/Application Support/Claude/claude_desktop_config.json`의 `mcpServers`에 넣고 Claude Desktop을 다시 켜요. 서버는 Claude Desktop이 필요할 때 켜요 (stdio). 경로는 내 컴퓨터에 맞게 바꿔요.
```json
{
  "mcpServers": {
    "potato-field": {
      "command": "/절대경로/potato-field-manager/.venv/bin/python",
      "args": ["/절대경로/potato-field-manager/mcp_server.py"],
      "env": { "POTATO_MEMBER": "내 이름" }
    }
  }
}
```
- MongoDB가 켜져 있어야 해요. `search_records`는 `.env`의 OpenAI 키도 필요해요
- 직접 켜서 확인할 때: `POTATO_MEMBER=내이름 python mcp_server.py` (MCP 메시지를 기다리며 멈춰 있는 게 정상이에요. `Ctrl+C`로 꺼요)

## 폴더 구조
```
potato-field-manager/
├── app.py              # Flask 앱 시작점 (기능별 라우트 등록)
├── db.py               # MongoDB 연결, 인덱스, 초기 데이터
├── helpers.py          # routes에서 같이 쓰는 도구 (오류 응답, 날짜 검사 등)
├── mcp_server.py       # MCP 서버 (tool 등록, 오류 응답, 호출 로그)
├── routes/             # ① 요청과 응답: 입력 검사, JSON 응답, 화면 주소
│   ├── pages.py        #   화면(HTML)
│   ├── project.py      #   프로젝트 정보, 팀원
│   ├── records.py      #   개인 기록
│   ├── core_times.py   #   코어타임
│   ├── posts.py        #   회고 게시판 (글, 댓글)
│   └── sprints.py      #   스프린트
├── services/           # ② 여러 단계의 규칙 (예: 글을 지우면 댓글도 지운다)
├── repositories/       # ③ DB 접근: MongoDB 쿼리는 여기에만 있어요 (컬렉션별 파일)
├── requirements.txt
├── .env.example        # 환경 변수 예시
├── docs/               # 개발 계획, 설계 문서
├── notebooks/          # 확인용 노트북 (rag.ipynb, mcp.ipynb)
├── templates/          # HTML 템플릿
└── static/
    ├── css/
    └── js/             # 화면별 JavaScript (fetch로 API 호출)
```
