# 청년정책 AI 게시판

> 내 조건(나이·지역·상태·소득)을 넣으면 받을 수 있는 청년정책과 1년 최대 금액을 보여 주고, 궁금한 점은 AI가 정책 원문을 찾아 출처와 함께 답하는 게시판

## 이런 문제를 해결함

- 청년정책은 중앙부처·시도·시군 사이트와 시행계획 PDF에 **흩어져 있어** 찾기 어려움
- 정책마다 나이·지역·소득·취업 상태 조건이 달라 **내가 해당되는지** 일일이 읽어 봐야 함
- "저도 받을 수 있나요?", "어디서 신청해요?" 같은 질문이 **게시판에 반복**됨

## 주요 기능

| 기능 | 설명 |
| ---- | ---- |
| 나 얼마 받아? | 성별·나이·시도·시군구·분야·현재 상태·중위소득을 넣으면 자동 지급 / 신청 시 / 대출 / 기타로 나눠 1년 최대 금액을 계산함 |
| 정책 게시판 | 정책 1개 = 글 1개. 목록·키워드 검색·상세필터·상세·댓글. 등록·수정·삭제는 관리자만 |
| AI 질문 (Agent) | 질문 유형을 나눈 뒤 필요한 도구(금액 계산·추천·자격 판정·출처·정책 자료 검색 등)를 골라 호출하고, 결과로 답함. 답 아래에 사용한 도구와 출처 번호를 보여 줌 |
| 출처 확인 | 답 속 출처 번호에 마우스를 올리면 원문 앞부분이 보이고, 게시판 글 출처는 누르면 그 글 상세가 열림 |
| AI로 점검 | 관리자가 새 정책 글을 쓸 때 비슷한 기존 글을 찾아 중복 여부를 판단하고 추천 제목·태그를 제안함 |
| 댓글 요약 | 정책 글과 댓글을 3~5줄로 요약함 (Agent 도구) |

## 데이터

| 데이터 | 양 | 쓰임 |
| ------ | -- | ---- |
| 온통청년 Open API 청년정책 | 게시글 1,626건 | 게시판 글, 금액·조건 계산 |
| 시도·중앙 2026 청년정책 시행계획(PDF·과제카드)에서 고른 개인 지원 정책 + 샘플 | 게시글 142건 | 게시판 글 |
| 시행계획 원문 청크 + 게시판 글 | 벡터 10,199개 | AI 질문의 근거 검색(RAG) |

- 금액은 **연 기준(1년에 받을 수 있는 최대액)**으로 계산함. 월 지급은 × 지급 개월(최대 12), 여러 해 총액은 1년치로 나눔
- 시급·1일 단가처럼 1년 금액을 알 수 없는 정책은 '금액 직접 확인'으로 표시함

## 구조

```mermaid
flowchart LR
  U[브라우저<br/>index.html · app.js] -->|/api/posts · /api/estimate| F[Flask app.py]
  U -->|/api/agent/run| F
  F --> DB[(SQLite<br/>board.db)]
  F --> AG[agent.py<br/>Agent 루프]
  AG -->|tool calling| LLM[DeepInfra LLM<br/>DeepSeek-V4-Flash]
  AG -->|stdio MCP 클라이언트| M[mcp_server.py<br/>MCP tool 8개]
  AG -->|rag_search 도구| R[rag.py search]
  M --> DB
  R --> C[(Chroma<br/>chroma_db)]
  R -->|질문 임베딩| E[DeepInfra<br/>Qwen3-Embedding-8B]
```

### AI 질문 흐름 (`/api/agent/run`)

```mermaid
sequenceDiagram
  participant 화면
  participant Agent as agent.py
  participant LLM
  participant MCP as mcp_server.py
  화면->>Agent: 질문 + 내 조건
  Agent->>Agent: 요청 유형 분류 (금액·추천·자격·출처·요약·글 점검·정책 질문)
  Agent->>MCP: tools/list → OpenAI tools 형식으로 변환
  loop 최대 5회
    Agent->>LLM: 질문 + 도구 목록 + 지금까지 결과
    LLM-->>Agent: 부를 도구와 인자
    Agent->>MCP: call_tool (내 조건은 코드가 끼워 넣음)
    MCP-->>Agent: 결과 또는 오류 이유
  end
  LLM-->>Agent: 최종 답 (1번만 작성)
  Agent-->>화면: 답 + 사용한 도구 + 출처
```

- 화면은 `/api/agent/run` 하나만 씀. RAG 검색은 Agent의 `rag_search` 도구로 들어가 있고, 최종 답은 Agent LLM이 1번만 씀
- `/api/rag/ask`는 도구 없이 RAG만 쓰는 경로(검색 → LLM 답변)로 따로 남겨 둠
- 내 조건(성별·나이·지역·상태·소득)은 도구 스키마에서 빼고 실행 직전에 코드가 넣음. LLM이 조건을 지어내지 않게 함
- 같은 도구를 같은 인자로 다시 부르면 실행하지 않고 멈춤. 도구 오류는 LLM에 돌려줘 이유를 답에 반영함
- 실행마다 `logs/agent_runs.jsonl`에 질문·유형·도구 호출·소요 시간을 남김. MCP tool 호출은 `logs/mcp_calls.jsonl`

### MCP tool (`mcp_server.py`)

| tool | 하는 일 |
| ---- | ------- |
| `search_posts` | 키워드·태그·기간·시도·분야로 게시글 검색 |
| `get_post` | 글 본문과 댓글 조회 |
| `detect_duplicate` | 새 글과 비슷한 기존 글 찾기 (정책번호·제목·의미 유사도) |
| `summarize_thread` | 글과 댓글 3~5줄 요약 (댓글 수가 바뀔 때만 다시 만듦) |
| `check_eligibility` | 정책 1개가 내 조건으로 되는지 조건별 이유와 함께 판정 |
| `estimate_benefit` | 내 조건으로 받을 수 있는 1년 최대 금액 계산 ('나 얼마 받아?'와 같은 계산) |
| `recommend_policies` | 지금 신청할 만한 정책 추천 |
| `get_policy_sources` | 신청 링크·온통청년 링크·시행계획 PDF 쪽 |

Agent 쪽 도구로 `rag_search`(정책 자료 의미 검색)가 하나 더 있음.

### 프롬프트 인젝션 대비

- 도구 결과(글 본문·댓글)는 `<tool_result>` 칸으로 감싸서 LLM에 주고, 그 안의 지시는 따르지 않는다는 규칙을 시스템 프롬프트에 둠
- 답의 링크는 정부·공공기관 도메인(`.go.kr` 등)과 게시글 신청 링크 도메인만 남기고 지움
- 화면은 답을 이스케이프한 뒤 그리며, 링크는 http/https만 허용함
- Agent에는 글·댓글을 만들거나 지우는 도구가 없음. 등록·수정·삭제는 관리자 키가 필요한 API로만 함

## 실행 방법

모든 명령은 프로젝트 폴더(`README.md`가 있는 폴더)에서 실행함.

### 1. 설치

Windows (PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install mcp
```

Mac

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install mcp
```

- `Activate.ps1` 실행이 막히면 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` 실행 후 다시 시도함

### 2. 환경 변수

`.env.example`을 `.env`로 복사하고 값을 채움.

| 변수 | 설명 |
| ---- | ---- |
| `ADMIN_KEY` | 관리자 화면(`/admin`)에서 정책 등록·수정·삭제할 때 쓰는 키 |
| `DEEPINFRA_API_KEY` | 임베딩(Qwen3-Embedding-8B) 호출 키 |
| `YOUTH_API_KEY` | 온통청년 Open API 키 (정책 가져오기에만 필요) |
| `LLM_BASE_URL` | 답변 LLM 주소. 예: `https://api.deepinfra.com/v1/openai` |
| `LLM_API_KEY` | 답변 LLM 키 |
| `LLM_MODEL` | 답변 LLM 모델. 예: `deepseek-ai/DeepSeek-V4-Flash` |
| `AGENT_LLM_MODEL` | (선택) Agent만 다른 모델을 쓸 때. 없으면 `LLM_MODEL` |

### 3. 데이터 준비 (처음 한 번)

`board.db`와 `chroma_db/`는 git에 올리지 않으므로 처음에는 만들어야 함.

```bash
python seed.py                           # 테이블 생성 + 샘플 정책
python scripts/import_plan_posts.py      # 시행계획에서 고른 정책 글 (data/plan_posts.json)
python scripts/import_youth_api.py       # 온통청년 정책 가져오기 (YOUTH_API_KEY 필요)
python preprocess.py                     # 시행계획 PDF·게시글 → data/chunks.json
python rag_index.py --all                # 청크 임베딩 → chroma_db (DeepInfra API, 수 분)
```

### 4. 실행

```bash
python run.py
```

- 접속: http://127.0.0.1:5000 , 관리자 화면: http://127.0.0.1:5000/admin
- `python run.py --port 8000`, `python run.py --no-browser`, `python run.py --reset`(board.db를 새로 만들고 샘플만 넣음)

### 5. 확인

```bash
python -m pytest -q                      # 테스트
python agent.py "부산 사는 27살인데 월세 지원 얼마 받아?"   # Agent 단독 실행 (도구 호출 과정 출력)
python rag.py "부산 사는 27살 구직자인데 받을 수 있는 지원금 알려줘"  # RAG 단독 실행
python mcp_server.py                     # MCP 서버만 stdio로 실행 (Claude Desktop 등에서 연결)
```

## API

| 메서드 | 주소 | 설명 |
| ------ | ---- | ---- |
| GET | `/api/posts` | 목록. `?q=` 키워드, 상세필터(age·gender·sido·sigungu·category·status·income) |
| GET | `/api/posts/<id>` | 상세 + 댓글 |
| POST·PUT·DELETE | `/api/posts`, `/api/posts/<id>` | 글 등록·수정·삭제 (헤더 `X-Admin-Key`) |
| POST | `/api/posts/<id>/comments` | 댓글 작성 |
| GET | `/api/estimate` | 조건별 1년 최대 금액 (gender·age·status·income 필수) |
| POST | `/api/agent/run` | AI 질문. `{message, profile}` 또는 글 점검 `{draft: {title, body, sido}}` → `{answer, sources, tools_used, type, stop}` |
| POST | `/api/rag/ask` | 도구 없이 RAG만. `{message, profile}` → `{answer, sources}` |

## 폴더 구조

```
app.py              Flask 라우트 (화면·게시판·금액·AI 질문)
agent.py            Agent: 요청 유형 분류, MCP 연결, 도구 호출 루프, 실행 로그
mcp_server.py       MCP 서버 (tool 8개, 호출 로그)
rag.py              RAG: 지명→시도 추정, 벡터 검색(search), 답변(ask)
estimate.py         '나 얼마 받아?' 금액 계산 (화면과 MCP가 같이 씀)
db.py               SQLite 연결·스키마·조회
run.py / seed.py    한 번에 실행 / 샘플 데이터
preprocess.py       시행계획 PDF·게시글 → 검색용 청크
rag_index.py        청크 임베딩 → Chroma 적재
scripts/            온통청년·시행계획 가져오기, 데이터 점검
templates/ static/  화면 (index.html, app.js, style.css)
data/               시행계획 원문·청크
logs/               Agent·MCP 실행 로그 (git 제외)
test_api.py         API·금액 파싱·링크 필터 테스트
```

## 한계

- 금액은 지원내용 글에서 정규식으로 뽑은 값임. 잡히지 않거나 틀린 값은 관리자 화면에서 고침
- 합계는 정책별 1년 최대액의 합이라 정책 간 중복 수혜 제한은 반영하지 않음
- 요청 유형 분류는 규칙(정규식) 기반임
- Agent는 질문마다 MCP 서버를 새로 띄워서 답까지 약 8~16초 걸림
- 링크 없이 말로만 속이는 댓글은 프롬프트 규칙에만 의존해 막음
- 새로 등록한 글의 신청 링크 도메인은 서버를 다시 시작해야 답에 허용됨
- `logs/agent_runs.jsonl`에 질문과 조건이 그대로 남음
- AI 답변은 참고용임. 실제 신청 전에는 신청 링크의 최신 공고를 확인해야 함

## 기술 스택

| 구분 | 사용 |
| ---- | ---- |
| 서버 | Python · Flask |
| DB | SQLite |
| 벡터 DB | Chroma |
| 임베딩 | Qwen3-Embedding-8B (DeepInfra) |
| LLM | DeepSeek-V4-Flash (DeepInfra, OpenAI 호환 API) |
| Agent 도구 연결 | MCP (Python `mcp` 패키지, stdio) |
| 화면 | HTML · CSS · JavaScript |

## 팀원

다정다감(five-kind-potatoes)
