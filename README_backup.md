# 🥔 감자밭 협업 AI 매니저
다정다감(다정한 다섯 감자들, five-kind-potatoes) 팀의 협업 도우미예요. 감자밭에 쌓인 회고와 GitHub 기록을 함께 읽고, 협업이 잘 굴러가도록 답과 브리핑, 리포트를 줘요.

> 과제 "AI 응용한 게시판 도우미"를 겸해요. 게시판은 **팀원 개인 회고 게시판**이고, 그 위에 RAG, MCP, 에이전트를 붙였어요.

## 목차
[프로젝트 소개](#프로젝트-소개) · [사용 기술](#사용-기술) · [실행 방법](#실행-방법) · [환경 변수](#환경-변수-env) · [웹 화면](#웹-화면) · [API 목록](#api-목록) · [데이터 구조](#데이터-구조) · [RAG 구현 방식](#rag-구현-방식) · [MCP tool 목록](#mcp-tool-목록) · [Agent 처리 흐름](#agent-처리-흐름) · [통합 시나리오 실행 결과](#통합-시나리오-실행-결과) · [테스트 질문 5개와 결과](#테스트-질문-5개와-결과) · [구현하며 배운 점](#구현하며-배운-점) · [한계점과 개선 아이디어](#한계점과-개선-아이디어) · [코드 구조](#코드-구조)

## 프로젝트 소개
AI가 코드를 대신 짜 주는 시대에는 팀 프로젝트가 "각자 만들고 합치는 분업"으로 흐르기 쉬워요. 협업의 가치는 함께 정하고, 함께 검증하고, 함께 돌아보는 데 있어요. 감자밭은 이 과정을 기록하는 곳이고, AI 매니저는 그 기록을 읽고 팀을 돕는 역할이에요.

- **GitHub**: 팀이 "무엇을 했나" (결과)
- **감자밭**: 팀이 "어떻게 일했나" (과정). 오늘 기록(에너지, 한마디, 할 일), 개인 회고 게시판, 스프린트 팀 회고, 코어타임

**AI 매니저가 하는 일**
- 팀 기록 질문에 근거와 함께 답하기 ("지난 회의에서 로그인 방식 뭐로 정했지?")
- 회고 초안 점검: 비슷한 글 찾기, 제목과 태그 추천 (글쓰기 화면의 **AI로 점검**)
- 글과 댓글 흐름 요약 (글 상세의 **AI 요약**)
- 데일리 브리핑: 리뷰 기다리는 PR, 멈춘 이슈, 스프린트 목표와 Try
- 기간 리포트: 이번 주에 많이 나온 주제, 정한 것, 남은 고민

**지켜야 할 원칙**: 에너지, 한마디, 개인 회고는 민감한 기록이에요. AI 매니저는 사람을 평가하거나 비교하지 않고, **팀 단위의 사실과 질문**으로 말해요. 그래서 에너지와 한마디는 검색 대상에 넣지 않고, GitHub 기록도 작성자 없이 다뤄요.

개발 계획과 설계는 [docs/plan.md](docs/plan.md), 단계별 개발 기록은 [웹](docs/steps/web-dev-steps.md)과 [AI](docs/steps/ai-dev-steps.md) 단계 문서에 있어요.

## 사용 기술
| 영역 | 과제 권장 | 고른 것 |
|---|---|---|
| 프론트엔드 | HTML + CSS + JS | HTML, CSS, JavaScript (Jinja 템플릿으로 틀만, 데이터는 `fetch`) |
| 백엔드 | Flask | Flask |
| DB | MongoDB 등 | 로컬 MongoDB (Homebrew Community) |
| AI API | OpenAI 등 | OpenAI Responses API(채팅, function calling), 임베딩 API |
| Vector Store | Chroma, FAISS, 단순 벡터 검색 등 | **단순 벡터 검색**: 임베딩을 MongoDB `chunks`에 저장하고 코사인 유사도는 Python에서 계산 |
| MCP | | 공식 Python SDK `mcp` (서버: stdio, 클라이언트: 에이전트), GitHub 공식 MCP 서버(원격, 읽기 전용) |
| Agent | | 프레임워크 없이 직접 만든 반복 루프 |

> 로컬 MongoDB Community에서 `$vectorSearch`를 쓰려면 `mongot` 프로세스가 따로 필요해서, 유사도는 Python에서 계산해요. 조각이 300개 남짓이라 충분히 빨라요.

## 실행 방법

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
# 확인용 노트북까지 쓰려면: pip install -r requirements-dev.txt

cp .env.example .env           # 환경 변수 파일 만들기 → OpenAI 키와 모델 이름을 채워요
```

### 3. 샘플 데이터와 RAG 조각
```bash
flask sample-data              # 샘플(스프린트 3개, 회고 글 31개, 댓글 40개, 코어타임 11개)을 넣고 조각을 다시 만들어요
flask sample-data --clear      # 샘플만 지워요 (실제로 쓰기 시작할 때)

flask reindex                  # 조각을 처음부터 다시 만들어요 (GitHub 토론 포함)
flask reindex --failed         # 임베딩이 없는 조각만 다시 만들어요 (키를 나중에 넣었을 때)
flask reindex --discussions    # GitHub 토론 조각만 맞춰요 (바뀐 토론만)
```
샘플 문서에는 `sample: true`가 붙어 있어서 `--clear`가 실제 기록은 지우지 않아요.

### 4. 실행
```bash
source .venv/bin/activate
python app.py
```
브라우저에서 http://127.0.0.1:5001 을 열어요.

처음 실행하면 팀원 감자 5명(Hailey, Lee, Brian, Jay, Ron)이 자동으로 심어져요. 오른쪽 위에서 "나는 OO"를 고르고, **설정**에서 프로젝트 주제와 발표일을 입력하세요.

> macOS에서는 5000번 포트를 AirPlay가 쓰고 있어서 5001번 포트를 써요.

**VS Code 팁**: `Cmd+Shift+P` → **Python: Select Interpreter**에서 `.venv`를 고르면 import 경고가 사라져요.

## 환경 변수 (`.env`)
| 이름 | 설명 | 기본값 |
|---|---|---|
| `MONGO_URI` | MongoDB 주소 | `mongodb://localhost:27017` |
| `MONGO_DB` | 사용할 DB 이름 | `potato_field` |
| `OPENAI_API_KEY` | OpenAI API 키. 비워도 감자밭 기능은 그대로 되고, AI 기능만 안내가 떠요 | 없음 |
| `OPENAI_CHAT_MODEL` | 답변과 에이전트에 쓸 모델 | 없음 |
| `OPENAI_EMBED_MODEL` | 임베딩에 쓸 모델 | 없음 |
| `GITHUB_TOKEN` | 팀 저장소 읽기 전용 토큰 (PR, 이슈, Discussions 읽기). 비우면 GitHub 없이 브리핑하고 토론 조각은 건너뛰어요 | 없음 |
| `GITHUB_REPO` | 브리핑에서 PR과 이슈를 읽을 저장소 | `five-kind-potatoes/ai-board-assistant` |
| `GITHUB_DISCUSSIONS_REPO` | 조직 Discussions가 들어 있는 저장소 | `five-kind-potatoes/discussions` |
| `GITHUB_DISCUSSIONS_SKIP` | 조각으로 넣지 않을 토론 번호 (쉼표로 나눠요. 팀원 개인 기록 등) | 없음 |
| `POTATO_MEMBER` | MCP 서버를 쓰는 팀원 이름 (MCP 클라이언트 설정에 넣어요) | 없음 |
| `POTATO_BASE_URL` | MCP 검색 결과의 링크 앞에 붙일 주소 | `http://localhost:5001` |

`.env`에는 API 키 같은 비밀 값이 들어가요. GitHub에 올라가지 않도록 `.gitignore`에 넣어 뒀으니 커밋하지 마세요.

## 웹 화면
| 화면 | 주소 | 할 수 있는 일 |
|---|---|---|
| 🥔 감자밭 (메인) | `/` | 프로젝트 주제, 발표 D-day, 이번 스프린트, 오늘 코어타임. 팀원 감자마다 오늘 에너지, 한마디, 할 일 달성률 |
| ✏️ 오늘 기록 | `/today` | 에너지, 오늘의 한마디, 할 일 추가와 체크 |
| 👤 감자 개인 페이지 | `/members/<id>` | 에너지 추이, 지난 한마디, 할 일 달성 기록, 이 팀원의 회고 |
| 📝 회고 목록 | `/posts` | 제목, 작성자, **태그**, 작성일, 댓글 수 |
| 📝 회고 상세 | `/posts/<id>` | 본문, 태그, 댓글 쓰기·지우기, **AI 요약** 버튼 |
| 📝 회고 쓰기·고치기 | `/posts/new`, `/posts/<id>/edit` | 제목, 본문, 태그(0~5개) 입력. **AI로 점검** 버튼 → 비슷한 글, 추천 제목과 태그, "추천 태그 넣기" |
| 🏃 스프린트 | `/sprints` (`?id=<id>`로 바로 열기) | 목표, 기간, 역할, 메모, 팀 회고(Keep/Problem/Try), Try 실천 체크 |
| ☕ 코어타임 | `/coretime` | 오늘 코어타임 시간·주제·메모, 지난 기록 |
| 🤖 AI 매니저 | `/manager` | 질문 입력, 답변, **근거 목록**(종류, 날짜, 링크), 요청 유형, 사용한 도구, 실패한 도구. **오늘 브리핑** 버튼 |
| ⚙️ 설정 | `/settings` | 프로젝트 주제, 발표일, 팀원 관리 |

로그인은 없어요. 맨 위에서 "나는 OO"를 고르면 브라우저(`localStorage`)에 기억해 두고 글을 쓸 때 작성자로 써요.

## API 목록
모든 API는 JSON으로 주고받아요. 실패하면 `{"error": "안내 문장"}`과 4xx/5xx 상태 코드를 돌려줘요.

**과제 예시 API와의 짝**
| 과제 예시 | 감자밭 | 비고 |
|---|---|---|
| `GET /api/posts` | `GET /api/posts` | |
| `GET /api/posts/<id>` | `GET /api/posts/<id>` | 댓글 포함 |
| `POST /api/posts` | `POST /api/posts` | |
| `POST /api/posts/<id>/comments` | `POST /api/posts/<id>/comments` | |
| `POST /api/rag/ask` | `POST /api/manager/ask` | AI 매니저 화면 이름에 맞췄어요 |
| `POST /api/agent/run` | `POST /api/agent/run` | |

**전체 목록**
| 기능 | Method | Path | 하는 일 |
|---|---|---|---|
| 회고 게시판 | GET | `/api/posts` | 글 목록 (`?author_id=`로 팀원별) |
| | POST | `/api/posts` | 글 쓰기 `{author_id, title, content, tags}` (이번 스프린트에 자동으로 연결) |
| | GET | `/api/posts/<id>` | 글 상세와 댓글 |
| | PUT | `/api/posts/<id>` | 글 고치기 |
| | DELETE | `/api/posts/<id>` | 글 지우기 (댓글도 함께) |
| | POST | `/api/posts/<id>/comments` | 댓글 쓰기 |
| | DELETE | `/api/comments/<id>` | 댓글 지우기 |
| AI (RAG) | POST | `/api/manager/ask` | 질문 → 답변과 근거 `{question}` |
| | GET | `/api/manager/search?q=&k=` | 검색 결과만 (디버깅용) |
| AI (Agent) | POST | `/api/agent/run` | 자연어 요청 → 에이전트 실행 `{message, post_id?, draft?: {title, content}}` |
| 개인 기록 | GET | `/api/records?date=` | 그날 팀원 전체 기록 |
| | GET | `/api/members/<id>/records` | 한 팀원의 지난 기록 |
| | GET, PUT | `/api/records/<member_id>/<date>` | 하루 기록 보기, 저장 |
| 스프린트 | GET, POST | `/api/sprints` | 목록, 만들기 |
| | GET | `/api/sprints/current` | 이번 스프린트 |
| | PUT, DELETE | `/api/sprints/<id>` | 고치기, 지우기 |
| | PUT | `/api/sprints/<id>/retro` | 팀 회고(Keep/Problem/Try) 저장 |
| | PUT | `/api/sprints/<id>/tries/<index>` | Try 실천 체크 |
| 코어타임 | GET | `/api/core-times` | 지난 코어타임 |
| | GET, PUT | `/api/core-times/<date>` | 그날 코어타임 보기, 저장 |
| 프로젝트·팀원 | GET, PUT | `/api/project` | 프로젝트 주제, 발표일 |
| | GET, POST | `/api/members` | 팀원 목록, 더하기 |
| | PUT, DELETE | `/api/members/<id>` | 팀원 고치기, 지우기 |

## 데이터 구조
MongoDB 컬렉션이에요. 자세한 문서 예시는 [docs/plan.md](docs/plan.md#db-설계)에 있어요.

| 컬렉션 | 담는 것 | 주요 필드 |
|---|---|---|
| `posts` | 개인 회고 글 | `author_id`, `sprint_id`, `title`, `content`, `tags`(0~5개), `created_at`, `updated_at` |
| `comments` | 회고 글의 댓글 | `post_id`, `author_id`, `content`, `created_at` |
| `members` | 팀원 | `name`, `color` |
| `daily_records` | 개인 기록 (팀원 한 명의 하루당 1개) | `member_id`, `date`, `energy`, `message`, `todos: [{text, done}]` |
| `sprints` | 스프린트 | `goal`, `start_date`, `end_date`, `roles`, `note`, `retro: {keep, problem}`, `tries: [{text, done}]` |
| `core_times` | 코어타임 (하루 1개) | `date`, `time`, `topic`, `note` |
| `project` | 프로젝트 정보 (문서 1개) | `topic`, `start_date`, `presentation_date` |
| `chunks` | RAG 검색 조각 | 아래 예시 |
| `tool_logs` | MCP tool 호출과 에이전트 실행 로그 | 아래 예시 |

과제 예시처럼 글 하나에 댓글을 넣지 않고 `posts`와 `comments`를 나눴어요. 태그는 글 안에 배열로 둬요.

```js
// posts
{ _id, author_id, sprint_id, title: "로그인 방식, JWT로 정했다",
  content: "오늘 코어타임 주제는 로그인 방식이었다...",
  tags: ["인증", "백엔드", "회의"], created_at, updated_at }

// chunks — 원본 하나가 여러 조각이 될 수 있어요
{ source_type: "post",          // post | comment | sprint_retro | core_time | discussion
  source_id, post_id, seq: 0,
  text: "[회고 글] 로그인 방식, JWT로 정했다 · Brian · 2026-12-04 · 스프린트 12/4~12/7 · 태그 #인증, #백엔드, #회의 (1/2)\n오늘 코어타임 주제는...",
  url: "/posts/<id>", date: "2026-12-04",
  embedding: [0.01, ...],       // 키가 없거나 실패하면 null → flask reindex --failed
  created_at }

// tool_logs — MCP 서버가 tool 호출마다
{ source: "agent", tool: "search_records", run_id, member: "", arguments: {...},
  ok: true, summary: {query: "로그인 방식", results: "5개"}, duration_ms: 412, created_at }
// 실패면 ok: false, error_code: "INVALID_INPUT", error_message
// tool_logs — 에이전트가 실행마다
{ source: "agent", kind: "agent_run", run_id, message, type: "question", reason,
  steps: [{round, tool, arguments, ok, duration_ms}], tools_used, failures,
  answer: "앞 300자", ok, duration_ms, created_at }
```

## RAG 구현 방식
```
원본 저장 → 조각 만들기 → 임베딩 → chunks에 저장
질문 → 질문 임베딩 → 코사인 유사도 + 키워드 일치도 → 근거 충분한지 판단 → top-k 조각을 context로 LLM 답변 → [번호] 근거 링크
```

**1. 조각 만들기** (`services/rag.py`)
| 원본 | 조각에 담는 내용 | 근거 링크 |
|---|---|---|
| 회고 글 | 제목, 작성자, 작성일, 스프린트 기간, **태그**, 본문 | `/posts/<id>` |
| 댓글 | 어느 글의 댓글인지(글 제목), 작성자, 작성일, 내용 | `/posts/<글 id>` |
| 스프린트 팀 회고 | 기간, 목표, 메모, Keep, Problem, Try | `/sprints?id=<id>` |
| 코어타임 | 날짜, 시간, 주제, 메모 | `/coretime` |
| GitHub 토론 | 제목, 카테고리, 작성일, 소제목 경로, 본문 (작성자는 빼요) | GitHub URL |

- 긴 본문은 **500자 안팎**으로 나누고, 조각마다 앞머리(제목, 작성자, 날짜 등)를 붙여서 조각만 봐도 맥락을 알 수 있게 해요
- GitHub 토론(회의록 1~1.8만 자)은 **Markdown 소제목으로 먼저 나누고** 500자로 자른 뒤 `[큰 제목 > 작은 제목]`을 붙여요
- 에너지, 한마디, 할 일은 넣지 않아요
- 지금 조각 수: 회고 글 34, 댓글 41, 팀 회고 4, 코어타임 13, GitHub 토론 233 (모두 325개)

**2. 자동 갱신**: 글, 댓글, 스프린트, 코어타임, 팀원을 쓰거나 고치거나 지우면 `services/`에서 그 원본의 조각을 다시 만들어요. 키가 없거나 임베딩이 실패해도 원본 저장은 성공해요. GitHub 토론은 `flask reindex --discussions`를 돌릴 때 바뀐 토론만 다시 만들어요.

**3. 검색** (`rag.search()`)
- 질문을 임베딩하고, 임베딩이 있는 조각과 **코사인 유사도**를 계산해요
- **키워드 일치도**(0~1): 질문 낱말이 조각에 들어 있는 정도. 드문 낱말일수록 무겁게(IDF), 조사와 "뭐지" 같은 말은 빼요
- 순위는 `유사도 + 0.2 × 일치도`, 기본 top-k는 5
- `since`, `until`, `source_types` 필터는 유사도 계산 전에 걸러요

**4. 근거 부족 판단**: `유사도 ≥ 0.42` **또는** `일치도 ≥ 0.5`인 조각만 근거로 인정해요. 하나도 없으면 LLM을 부르지 않고 "관련 기록이 부족해요"라고 답해요.

**5. 답변** (`rag.answer()`): 찾은 조각에 `[1]`, `[2]` 번호를 붙여 context로 넣고, 근거에 없는 건 지어내지 않게 해요. 답에 실제로 쓴 번호의 조각만 근거 목록(종류, 날짜, 링크)으로 보여 줘요.

## MCP tool 목록
감자밭 기능을 AI가 부를 수 있는 tool로 내놓는 MCP 서버예요 (`mcp_server.py`, stdio). tool은 DB 기능 하나씩이 아니라 **AI에게 시키고 싶은 일** 단위로 만들었어요. 쓰는 쪽은 둘이에요: 팀원 본인(Claude Desktop 같은 MCP 클라이언트)과 AI 매니저 에이전트.

| tool | 입력 | 하는 일 | 읽기/쓰기 |
|---|---|---|---|
| `search_records` | `query`, `k`(1~20), `since`, `until`, `source_types` | 팀 기록(회고 글, 댓글, 팀 회고, 코어타임, GitHub 토론) 검색. 과제의 `search_posts` | 읽기 |
| `get_post` | `post_id` | 글 제목, 작성자, 날짜, 태그, 본문, 댓글 | 읽기 |
| `detect_duplicate` | `title`, `content` | 초안과 비슷한 기존 글 (글 단위, 점수). 최고 점수 0.75 이상 `same`, 0.5 이상 `similar`, 아니면 `new` | 읽기 |
| `suggest_tags` | `title`, `content` | 비슷한 글들의 태그와 자주 쓰는 태그를 후보로 (고르는 건 LLM) | 읽기 |
| `get_current_sprint` | 없음 | 이번 스프린트 기간, 목표, 메모, 역할, 지난 스프린트의 Try | 읽기 |
| `get_my_todos` | `date` | 내 할 일 목록 (본인 전용) | 읽기 |
| `add_todo` | `text` | 오늘 할 일 더하기 (본인 전용) | 쓰기 |
| `set_todo_done` | `number`, `text`, `done` | 오늘 할 일 체크·해제. 번호와 텍스트가 둘 다 맞을 때만 (본인 전용) | 쓰기 |

과제 예시의 `summarize_thread`(요약)와 `create_post_draft`(제목·태그 초안)는 tool로 만들지 않고, 에이전트가 `get_post`, `suggest_tags` 결과를 보고 LLM이 해요. tool은 사실을 가져오고, 글을 만드는 건 tool을 부른 LLM이 하게 나눴어요.

**입력값 검증** (두 겹)
- SDK가 입력 형식(JSON Schema)으로 타입, 필수 값, 범위(`k`는 1~20, `number ≥ 1`)를 먼저 막아요
- `services/tools.py`가 날짜 형식, 글자 수, `post_id` 형식, 번호와 텍스트가 맞는지처럼 값과 DB를 봐야 아는 규칙을 확인해요

**오류 응답**: 실패해도 서버는 멈추지 않고, MCP 오류 결과(`isError: true`)로 `[코드] 안내 문장`을 돌려줘요.
| 코드 | 언제 |
|---|---|
| `NO_MEMBER` | `POTATO_MEMBER`가 없거나 그런 팀원이 없을 때 (할 일 tool) |
| `INVALID_INPUT` | 입력값이 비었거나 형식, 범위가 틀렸을 때 |
| `NOT_FOUND` | 없는 글, 없는 번호의 할 일, 이번 스프린트가 없을 때 |
| `CONFLICT` | 번호와 텍스트가 맞지 않거나, 할 일이 30개로 꽉 찼을 때 |
| `AI_UNAVAILABLE` | OpenAI 키가 없거나 API가 실패했을 때 |
| `INTERNAL` | 그 밖의 오류 (자세한 내용은 로그에만) |

**호출 로그**: 모든 호출(성공, 실패, SDK가 막은 호출)을 `mcp_server.py`의 `call_tool` 한곳에서 감싸 MongoDB `tool_logs`에 남겨요. tool 이름, 부른 쪽, 팀원, 입력값, 성공 여부, 오류 코드, 걸린 시간, 결과 요약(개수만).

**"나"는 서버를 켤 때 정해요**: tool 입력으로 팀원을 받지 않고 환경 변수 `POTATO_MEMBER`로 정해서, 남의 할 일은 보거나 고칠 수 없어요. 에이전트는 이 값 없이 서버를 띄워서 할 일 tool을 쓰지 않아요.

**GitHub MCP 서버**: 에이전트는 GitHub 공식 MCP 서버(`https://api.githubcopilot.com/mcp/`)에도 읽기 전용(`X-MCP-Readonly: true`)으로 붙어서 `list_pull_requests`, `list_issues`만 써요. `owner`, `repo`는 LLM에게 받지 않고 `GITHUB_REPO`로 채우고, 결과는 번호, 제목, 날짜, 라벨, 며칠째인지만 남겨요 (작성자는 빼요).

확인용 노트북: [notebooks/mcp.ipynb](notebooks/mcp.ipynb) (MCP 클라이언트로 서버를 띄워 tool을 직접 불러 봐요)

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
- MongoDB가 켜져 있어야 해요. 검색 tool은 `.env`의 OpenAI 키도 필요해요
- 직접 켜서 확인할 때: `POTATO_MEMBER=내이름 python mcp_server.py` (MCP 메시지를 기다리며 멈춰 있는 게 정상이에요. `Ctrl+C`로 꺼요)

## Agent 처리 흐름
```
요청 → ① 유형 분류 → ② 유형별 tool과 지시문 고르기 → ③ MCP 서버에 붙기
     → ④ 반복 루프 [LLM이 tool 고르기 → 안전장치 → MCP로 tool 실행 → 결과를 LLM에게] (최대 5번)
     → ⑤ 최종 답변 → ⑥ 근거·사용한 도구·실패 정리 → 실행 로그
```
에이전트 프레임워크 없이 OpenAI Responses API의 function calling으로 직접 만들었어요 (`services/agent.py`). 무엇이 어떻게 도는지 보이게 하려고요.

**① 요청 유형 분류**: 첫 LLM 호출로 요청을 7가지 중 하나로 나눠요 (JSON으로 `type`과 이유).
| 유형 | 예시 | 쓸 수 있는 tool |
|---|---|---|
| `question` 기록 질문 | "지난 회의에서 로그인 방식 뭐로 정했지?" | `search_records` |
| `sprint` 스프린트 현황 | "이번 스프린트 목표랑 지난 Try 뭐였지?" | `get_current_sprint`, `search_records` |
| `draft_check` 초안 점검 | "이 회고 올려도 될까? 제목이랑 태그 추천해 줘" | `detect_duplicate`, `get_post`, `suggest_tags` |
| `summary` 글 요약 | "이 글 댓글 흐름 정리해 줘" | `get_post`, `search_records` |
| `briefing` 데일리 브리핑 | "오늘 브리핑 해 줘" | `get_current_sprint`, `list_pull_requests`, `list_issues` |
| `report` 기간 리포트 | "이번 주 많이 나온 주제 알려 줘" | `search_records`(기간 필터), `get_current_sprint` |
| `other` 그 밖 | "내 할 일 체크해 줘" | 없음 (할 수 있는 일을 안내) |

**②~④ 루프**: 유형마다 LLM에게 보여 주는 tool과 지시문이 달라요. 첫 번째 차례에는 tool을 꼭 하나 부르게 해서 기록을 보지 않고 답하지 않게 했어요. 오늘·이번 주·지난주 날짜는 코드에서 계산해 지시문에 넣어요.

**안전장치**
- 최대 반복 `MAX_STEPS = 5`. 넘으면 tool 없이 지금까지 모은 결과로 답을 마무리해요
- 같은 tool을 **같은 입력으로** 다시 부르면 실행하지 않고 `[BLOCKED] 이미 불렀어요`를 돌려줘요. 한 tool은 한 실행에 3번까지
- 유형에 없는 tool은 부를 수 없어요
- tool이 실패하면 `[코드] 안내`를 LLM에게 그대로 주고, 최종 답에 무엇을 왜 못 했는지 적게 해요. 실패는 `failures`에도 담아요
- 답에는 링크를 쓰지 않고 `[번호]`만 써요. 링크는 화면이 근거 목록으로 보여 줘요 (LLM이 주소를 지어낸 적이 있어서)

**⑤~⑥ 결과**: `{type, reason, answer, tools_used, failures, sources, steps, draft_review}`. 화면에 답변 아래로 유형, 사용한 도구(부른 횟수, 실패), 근거 목록, 실패한 도구를 보여 줘요.

**실행 로그**: 실행마다 `tool_logs`에 `kind: "agent_run"`으로 요청, 유형, 단계별 tool과 입력, 성공 여부, 걸린 시간, 답 요약을 남겨요. tool 호출 하나하나는 MCP 서버가 같은 `run_id`로 따로 남겨요.

확인용 노트북: [notebooks/agent.ipynb](notebooks/agent.ipynb), [notebooks/rag.ipynb](notebooks/rag.ipynb)

## 통합 시나리오 실행 결과
글쓰기 화면에서 초안을 쓰고 **AI로 점검**을 누르면, 에이전트가 `draft_check`로 비슷한 글을 찾고 MCP tool로 그 글을 열어 본 뒤 제안해요. 저장은 사람이 해요.

> 2026-12-15, 샘플 데이터(회고 글 32개)와 `gpt-6-luna`로 실행했어요. 화면과 같은 `agent.run()`을 불렀어요.

**입력** (글쓰기 화면의 초안)
```
제목: 리뷰가 너무 늦다
본문: PR을 올리면 리뷰가 하루 넘게 걸려서 다음 작업을 시작하지 못하고 기다리기만 했다.
      승인 인원을 줄이거나 리뷰 시간을 정해 두면 어떨까? 다음 코어타임에 이야기해 보고 싶다.
```

**실행 과정**
| 차례 | tool | 결과 |
|---|---|---|
| 1 | `detect_duplicate` | 비슷한 글: "리뷰를 기다리다 하루가 갔다"(0.754), "리뷰 승인 1명으로 바꾼 첫날"(0.712), "PR 리뷰 규칙을 바꿨다"(0.702) → `same` |
| 1 | `suggest_tags` | 태그 후보 |
| 2 | `get_post` ×2 | 위 두 글을 열어 초안과 정말 겹치는지 확인 |

**결과** (화면에 보이는 것)
| 항목 | 결과 |
|---|---|
| 중복 가능성 | **거의 같은 글 있음** |
| 판단 이유 | 초안은 리뷰 지연과 대기, 승인 인원이나 리뷰 시간 논의가 중심이라 12월 6일 글과 거의 같아요. 이후 12월 8일에는 승인 인원을 1명으로 줄이고 코어타임 첫 30분을 리뷰 시간으로 정한 기록도 있어요. 새 글보다 최신 기록에 댓글로 진행 상황이나 추가 의견을 남기는 편이 좋아요. |
| 관련 글 | 리뷰를 기다리다 하루가 갔다 (12/6), 리뷰 승인 1명으로 바꾼 첫날 (12/8), PR 리뷰 규칙을 바꿨다 (12/8) — 각각 링크 |
| 제안 | **기존 글에 댓글로 남기기** → "리뷰 승인 1명으로 바꾼 첫날" |
| 추천 제목 | PR 리뷰 대기와 리뷰 시간 개선 |
| 추천 태그 | #코드리뷰 #협업 #회의 ("추천 태그 넣기"로 입력칸에 채워요) |
| 사용한 도구 | `detect_duplicate` 1번, `suggest_tags` 1번, `get_post` 2번 |

새로운 주제의 초안(예: 운영체제 공부)은 `new`로 판단해서 "비슷한 글 없음"과 함께 새 글로 올리라고 제안하고, 제목과 태그를 추천해요.

## 테스트 질문 5개와 결과
> 2026-12-15, AI 매니저 화면과 같은 `POST /api/agent/run` 경로(`agent.run()`)로 실행했어요. 답은 받은 그대로이고, 리포트만 근거 번호 일부를 줄였어요.

| # | 질문 | 유형 | 사용한 도구 | 결과 |
|---|---|---|---|---|
| 1 | 지난 회의에서 로그인 방식 뭐로 정했지? | `question` | `search_records` ×2 | ✅ 코어타임 기록과 회고 글을 근거로 답함 |
| 2 | 우리팀 지각비 규칙이 뭐더라? | `question` | `search_records` ×1 | ✅ GitHub 토론(팀 규칙)을 근거로 답함 |
| 3 | 지난주 많이 나온 주제 알려 줘 | `report` | `get_current_sprint` ×1, `search_records` ×3 | ✅ 12/7~12/13 기록만으로 리포트 |
| 4 | 오늘 브리핑 해 줘 | `briefing` | `get_current_sprint`, `list_pull_requests`, `list_issues` (GitHub) | ✅ PR·이슈가 없으면 없다고 함 |
| 5 | 지난번 회식 장소 어디였지? | `question` | `search_records` ×1 | ✅ 기록에 없어서 "찾지 못했어요" |

**1. 지난 회의에서 로그인 방식 뭐로 정했지?**
> 세션 대신 JWT로 정했어요. 액세스 토큰은 30분, 리프레시 토큰은 7일로 하고, 리프레시 토큰은 httpOnly 쿠키에 저장하기로 했어요. 비밀번호는 bcrypt로 해시해 저장하고, 로그아웃한 리프레시 토큰은 DB 블랙리스트에 넣기로 했어요. [7][8]

- 근거: [7] 코어타임 2026-12-04 "로그인 방식 정하기" (`/coretime`), [8] 회고 글 "로그인 방식, JWT로 정했다" (`/posts/<id>`)
- 처음엔 토론에서만 찾았다가(`source_types: ["discussion"]`) 맞는 게 없자 "인증 로그인 결정"으로 전체를 다시 찾았어요

**2. 우리팀 지각비 규칙이 뭐더라?**
> 지각 페널티는 1,000원이에요. 예정된 지각은 전날 24:00까지 알리고, 당일 지각도 병가 등의 사유가 있으면 페널티에서 제외돼요. [1]

- 근거: [1] GitHub 토론 "✨ TEAM 목표 & RULE ✨" [2. 시간 엄수] (github.com/orgs/five-kind-potatoes/discussions/3)
- 유사도는 0.275로 기준(0.42)보다 낮지만 키워드 일치도로 근거가 됐어요. 짧은 질문을 보완하려고 키워드 일치도를 더한 이유예요

**3. 지난주 많이 나온 주제 알려 줘**
> · 기간: 2026-12-07~2026-12-13
> · 많이 나온 주제: RAG·검색 품질(쿼리, 임베딩, 필터 우선순위) [21][23], 팀 운영·스프린트 회고와 협업 [1][26], 배포 전 테스트·API 문서화 [38][41][46], 프로젝트 주제 선정 기준 [19].
> · 정한 것: 3일 단위로 스프린트를 운영하고, 끝날 때 팀 회고를 하며, 진행 중 막히면 바로 공유해 함께 해결하기로 했어요 [1].
> · 남은 고민: 검색 품질을 판단할 기준값을 정하는 일, 질문과 필터 조건이 충돌할 때의 우선순위, AI를 활용한 협업 방식이 남아 있어요 [21][22][23].
> · Try 실천 여부: Swagger 자동 생성, 배포 전 수동 테스트 체크리스트, 큰 PR을 300줄 이하로 나누기 모두 아직 체크 전이에요.
> · 다음 코어타임에 이야기해 볼 질문: 검색 결과의 품질을 비교할 기준값을 어떻게 정하면 좋을까요? [23]

- `search_records`를 `since: 2026-12-07, until: 2026-12-13, k: 20`으로 좁혀 "정한 것 결정", "문제 고민 어려움", "배운 것 좋았던 것"으로 세 번 찾았어요
- 근거 9개: GitHub 토론(코어타임 회의록, 팀장 커피챗 전달사항, 프로젝트 주제), 회고 글 2개, 스프린트 팀 회고 1개 — 모두 그 주 기록이에요

**4. 오늘 브리핑 해 줘**
> · 이번 스프린트: 목표는 주제 정하기이고, 12월 19일 종료까지 4일 남았어요.
> · 리뷰 기다리는 PR: 0개, 없어요.
> · 멈춘 이슈: 0개, 없어요.
> · 지난 Try: API 명세를 Swagger로 자동 생성하기, 배포 전 주요 흐름 수동 테스트 체크리스트 돌리기, 큰 PR을 300줄 이하로 쪼개기 모두 아직 체크 전이에요.
> · 오늘 코어타임 주제 제안: 주제를 정할 때 어떤 기준을 함께 볼까요? 지난 Try를 이번 스프린트에서 어떻게 확인하고 기록할까요?

- 팀 저장소에 열린 PR과 이슈가 없어서 지어내지 않고 "없어요"라고 했어요. 사람별 개수나 평가는 없어요
- `GITHUB_TOKEN`을 비우면 PR·이슈 줄에 "읽지 못했어요"와 이유를 적고 나머지로 브리핑해요

**5. 지난번 회식 장소 어디였지?**
> 기록에서 찾지 못했어요.

- `search_records("회식 장소")`가 기준을 넘는 조각을 하나도 찾지 못해서(`enough: false`) 근거 없이 답하지 않았어요

## 구현하며 배운 점
> 초안이에요. 단계 문서에 남긴 시행착오에서 골랐어요.

- **조각은 혼자 읽혀야 해요.** 조각마다 제목, 작성자, 날짜, 스프린트 기간 앞머리를 붙이니 근거만 봐도 무슨 이야기인지 알 수 있었어요. 스프린트 번호는 바뀔 수 있어서 기간으로 적었어요.
- **어떻게 자르는지가 점수를 바꿔요.** 회의록을 500자로만 자르면 여러 주제가 한 조각에 섞여서, 본문에 그대로 있는 "지각 페널티"도 유사도가 0.19였어요. 소제목으로 먼저 나누니 찾아졌어요.
- **기준 점수는 감이 아니라 숫자로 정했어요.** 노트북에서 기록에 있는 질문은 0.46~0.62, 없는 질문은 0.28~0.40이 나와서 그 사이 0.42로 정했어요. 중복 판단 기준(0.75, 0.5)도 같은 방법으로 정했어요.
- **임베딩 검색만으로는 짧은 질문에 약해요.** "지각 페널티 얼마야?"와 여러 주제가 섞인 조각은 0.24, 그 한 줄만 있는 조각은 0.67이었어요. 키워드 일치도를 더하니 해결됐어요. 반대로 에이전트가 검색어를 길게 늘리면 일치도가 떨어져서 "핵심 낱말로 짧게"를 tool 설명에 적었어요.
- **LLM이 잘 틀리는 일은 코드가 맡아요.** 날짜 계산(이번 주, 지난주), 링크 만들기(없는 주소를 지어낸 적이 있어요), 관련 글 id(tool로 실제로 본 글만 남겨요)는 코드에서 해요.
- **tool은 "시키고 싶은 일" 단위로.** DB 기능을 하나씩 옮기지 않고 "내 할 일 보기", "초안과 비슷한 글 찾기"처럼 만들었어요. 사실은 tool이 가져오고, 글은 LLM이 쓰게 나눴어요.
- **검증, 오류, 로그는 한곳에서.** `call_tool`을 감싸니 SDK가 막은 호출까지 모두 같은 형식의 오류와 로그로 남았어요. 에이전트 쪽 실패 처리도 이 `[코드] 안내` 형식 하나만 알면 됐어요.
- **외부 tool 결과는 줄여서 줘요.** GitHub 결과를 그대로 주면 너무 길고 사람 정보가 들어 있어서, 필요한 필드만 남겼어요. 페이지 넘기기 입력을 열어 두면 LLM이 큰 저장소에서 계속 넘기다 막혀서 숨겼어요.
- **루프를 직접 짜 보니 무엇이 도는지 보였어요.** LLM이 tool을 고르고 → 결과를 받고 → 다시 고르는 과정이 `steps`에 그대로 남아서, 반복 횟수, 같은 입력 막기, 첫 차례 tool 강제 같은 안전장치를 어디에 넣어야 할지 알 수 있었어요.

## 한계점과 개선 아이디어
| 한계 | 개선 아이디어 |
|---|---|
| 유사도를 Python에서 모든 조각과 계산해요. 지금(325개)은 빠르지만 기록이 쌓이면 느려져요 | MongoDB Atlas Vector Search나 pgvector, FAISS로 옮기기 |
| GitHub 토론 조각은 `flask reindex --discussions`를 돌릴 때만 최신이 돼요 | GitHub 웹훅으로 토론이 바뀔 때 바로 갱신하기 |
| 에이전트가 요청마다 감자밭 MCP 서버(stdio)를 새로 띄워요 | MCP 서버를 HTTP로 한 번 띄워 두고 붙기 |
| 키워드 일치도는 조사·말끝을 간단한 규칙으로 빼요. 형태소 분석이 아니라 놓치는 낱말이 있어요 | 형태소 분석기나 BM25 같은 하이브리드 검색 |
| 기준 점수(0.42, 0.5, 0.75)를 샘플 데이터로 정했어요 | 실제 기록이 쌓이면 노트북에서 다시 재 보기 |
| 유형 분류를 LLM 한 번에 맡겨서 애매한 요청은 틀릴 수 있어요 | 분류가 헷갈린 요청을 로그에서 모아 지시문 예시로 더하기 |
| 로그인이 없어서 "나는 OO"는 누구나 바꿀 수 있어요. MCP의 "나"도 설정 파일의 이름이에요 | 팀 규모에서는 괜찮지만, 넓게 쓰면 로그인과 MCP 인증(OAuth) 붙이기 |
| 과제의 "운영자 보조(논쟁이 심한 댓글 찾기)"는 만들지 않았어요 | 사람을 평가하지 않는 원칙과 맞지 않아서예요. 대신 "이 글 댓글 흐름 정리"(요약)로 팀이 함께 보게 했어요 |

## 코드 구조
요청은 **routes → services → repositories → MongoDB** 순서로 흘러요.
- **routes/**: 요청을 읽고 검사한 뒤, 결과를 JSON으로 돌려줘요. DB를 직접 건드리지 않아요.
- **services/**: 쿼리 하나로 끝나지 않는 규칙을 모아요 (글을 지우면 댓글과 조각도 지운다 등). 단순 조회는 routes에서 repositories를 바로 불러도 돼요.
- **repositories/**: MongoDB 쿼리만 있어요. Flask를 모르는 순수 함수라서 MCP tool이나 노트북에서도 그대로 써요.

```
potato-field-manager/
├── app.py              # Flask 앱 시작점 (라우트, 명령 등록)
├── commands.py         # flask reindex, flask sample-data
├── db.py               # MongoDB 연결, 인덱스, 초기 팀원
├── helpers.py          # routes에서 같이 쓰는 도구 (오류 응답, 날짜 검사 등)
├── mcp_server.py       # 감자밭 MCP 서버 (tool 등록, 오류 응답, 호출 로그)
├── sample_data.py      # 샘플 데이터 (sample: true)
├── routes/             # ① 요청과 응답
│   ├── pages.py        #   화면(HTML)
│   ├── posts.py        #   회고 게시판 (글, 댓글)
│   ├── manager.py      #   AI 매니저 RAG (/api/manager)
│   ├── agent.py        #   에이전트 (/api/agent/run)
│   ├── records.py      #   개인 기록
│   ├── sprints.py      #   스프린트
│   ├── core_times.py   #   코어타임
│   └── project.py      #   프로젝트 정보, 팀원
├── services/           # ② 여러 단계의 규칙
│   ├── rag.py          #   조각 만들기, 자동 갱신, 검색, 답변
│   ├── tools.py        #   MCP tool 내용 (검증 → 실행 → 결과 정리)
│   ├── agent.py        #   유형 분류, 반복 루프, 안전장치, 실행 로그
│   ├── mcp_client.py   #   감자밭·GitHub MCP 서버에 붙기
│   ├── github_discussions.py  # GitHub 토론 가져오기 (GraphQL)
│   └── posts.py, records.py, sprints.py, core_times.py, members.py
├── repositories/       # ③ DB 접근: MongoDB 쿼리는 여기에만 (컬렉션별 파일, chunks.py, tool_logs.py 포함)
├── notebooks/          # 확인용 노트북 (rag.ipynb, mcp.ipynb, agent.ipynb)
├── templates/          # HTML 템플릿
├── static/             # css/, js/ (화면별 JavaScript, fetch로 API 호출)
├── docs/               # 개발 계획(plan.md), 단계별 개발 기록(steps/)
├── requirements.txt    # requirements-dev.txt는 노트북용 (jupyter)
└── .env.example        # 환경 변수 예시
```
