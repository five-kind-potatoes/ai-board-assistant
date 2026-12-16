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
| 시행계획 원문 청크 8,555개 + 게시판 글 1,644개 | 벡터 10,199개 | AI 질문의 근거 검색(RAG) |

- 금액은 **연 기준(1년에 받을 수 있는 최대액)**으로 계산함. 월 지급은 × 지급 개월(최대 12), 여러 해 총액은 1년치로 나눔
- 시급·1일 단가처럼 1년 금액을 알 수 없는 정책은 '금액 직접 확인'으로 표시함

## 화면

| 화면 | 내용 |
| ---- | ---- |
| 첫 화면 | 성별 → 나이 → 지역 → 분야 → 현재 상태 → 중위소득을 한 칸씩 입력. 다 입력하면 '나 얼마 받아?' 결과로 넘어감 |
| 나 얼마 받아? | 조건 입력 폼 + 결과 4칸(자동 지급 / 신청 시 / 대출 / 기타). 칸마다 합계와 정책 목록, 정책을 누르면 상세 |
| AI 질문 | 계산 후 아래에 질문창(300자). 답은 마크다운으로 보이고, 출처 번호·출처 목록·사용한 도구가 함께 나옴 |
| 보조금 게시판 | 전체 / 신청 필요 / 자동 지급 / 대출 / 기타 탭, 키워드 검색, 상세필터. 글 상세에서 댓글 작성 |
| 관리자 (`/admin`) | 관리자 키 입력 후 정책 등록·수정·삭제. 등록 화면에서 'AI로 점검' |

## 데이터 구조 (SQLite `board.db`)

**posts** (정책 글 1개 = 행 1개)

| 칼럼 | 설명 |
| ---- | ---- |
| `id`, `title`, `body` | 번호, 정책명, 본문 |
| `agency`, `category`, `sido`, `sigungu` | 담당 기관, 분야(주거·취업 등), 시도, 시군구 |
| `age_min`, `age_max`, `gender` | 나이 조건, 성별 조건(빈값 = 무관) |
| `eligible_status`, `exclude_status` | 대상·제외 현재 상태 (쉼표 구분) |
| `income_limit` | 소득 상한 (기준 중위소득 %) |
| `support_amount`, `support_years`, `support_type` | 1년 최대 금액(원), 최대 지원 연수, 지원 형태 요약 |
| `apply_type` | `apply`(신청 필요) / `auto`(자동 지급) / `loan`(대출) |
| `apply_period`, `apply_url`, `tags` | 신청 기간, 신청 링크, 태그 |
| `source_id` | 온통청년 정책번호 (중복 가져오기 방지) |
| `summary`, `summary_updated_at`, `summary_comment_count` | 댓글 요약 캐시 |
| `created_at` | 작성 시각 |

**comments**: `id`, `post_id`(→ posts.id, 글 삭제 시 같이 삭제), `author`, `content`, `created_at`

**Chroma `policies` 컬렉션**: 청크 본문 + 메타데이터(`source`=pdf/post, `sido`, `file`, `page`, `title`, `post_id`, `beneficiary`=개인/기관/확인필요)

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

### RAG 설정 (`preprocess.py` · `rag_index.py` · `rag.py`)

| 항목 | 값 |
| ---- | -- |
| 청크 | 최대 700자, 앞 청크와 100자 겹침, 50자 미만 버림. 게시판 글은 글 1개 = 청크 1개 |
| 임베딩 | Qwen3-Embedding-8B (DeepInfra, 4096차원). 질문에만 지시문(Instruct)을 붙임 |
| 벡터 DB | Chroma, 코사인 거리 |
| 검색 범위 | 질문 속 지명(예: 목포 → 전남)이나 내 시도 + 전국. 수혜 대상이 '기관'인 자료는 뺌 |
| top-k | 5개 (중복 제거 전 10개를 가져옴) |
| 거리 기준 | 0.35보다 먼 조각은 버림 (재임베딩 후 시험: 정책 질문 0.17~0.32, 무관 질문 0.44) |
| 근거 부족 | 남는 조각이 0개면 LLM을 부르지 않고 "제공된 자료에서 찾지 못했습니다"로 답함. Agent에서는 `rag_search`가 NOT_FOUND를 돌려주고, LLM은 근거 없는 내용을 말하지 않는다는 규칙을 따름 |
| 출처 | 답의 문장마다 [번호]. rag_search 자료와 MCP 도구 결과 속 게시글에 번호를 이어서 매기고, 같은 글은 같은 번호. 게시글 번호를 누르면 그 글 상세가 열림 |

### Agent 설정 (`agent.py`)

| 항목 | 값 |
| ---- | -- |
| 요청 유형 분류 | 규칙(정규식) 7종: 금액 / 추천 / 자격 / 출처·링크 / 요약 / 글 점검 / 정책 질문(기본). 유형별 권장 도구 순서를 시스템 프롬프트에 넣음 |
| 도구 | MCP tool 8개 + `rag_search` |
| 최대 반복 | LLM ↔ 도구 왕복 5회. 넘으면 도구 없이 지금까지 결과로 답함 |
| 반복 호출 중단 | 같은 도구 + 같은 인자는 실행하지 않음. 한 차례가 전부 반복이면 바로 답을 받음 |
| 실패 처리 | 도구 오류(인자 오류·없는 글·서버 오류)를 LLM에 돌려줘 인자를 고쳐 다시 부르거나 이유를 답에 씀 |
| 실행 로그 | `logs/agent_runs.jsonl`: 시각, 질문, 조건, 유형, 멈춘 이유(answered / max_steps / repeated_call / error), 도구 호출별 인자·성공·결과 요약·ms, 전체 ms |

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

## 통합 시나리오: 새 글 'AI로 점검'

관리자가 등록 화면에서 정책명·시도·설명을 적고 'AI로 점검'을 누르면 `/api/agent/run`에 `draft`로 보냄 → 유형 '글 점검' → `detect_duplicate`로 비슷한 글 후보 → 가장 비슷한 글을 `get_post`로 열어 비교 → 중복 판단 + 추천 제목 + 태그를 답함.

예시 (제목 "청년 월세 지원", 시도 부산, 설명 "부산 무주택 청년 월 20만원")
- 사용한 도구: 중복 글 찾기 → 글 조회
- 판정: 1번 글 '청년월세 지원'(전국, 0.89)과 **유사(similar)**, 완전 중복은 아님. 부산 '평생함께 청년모두가 주거비 지원사업'(1937번)도 비슷한 글로 안내
- 추천 제목: "부산 청년 월세 지원 (월 20만원)" / 태그: 부산, 월세, 무주택, 주거지원, 청년

## 테스트 질문과 결과

조건: 여성, 만 26세, 전남 순천시, 구직, 중위소득 80% (2026-12-15 실행, 질문당 8~16초)

| # | 질문 | 유형 | 사용한 도구 | 결과 |
| - | ---- | ---- | ----------- | ---- |
| 1 | 순천 사는데 1년에 최대 얼마 받을 수 있어? | 금액 | estimate_benefit | 자동 지급·신청 시·대출 칸별 금액과 대표 정책을 안내 |
| 2 | 지금 신청할 만한 정책 3개 추천해줘 | 추천 | recommend_policies, rag_search | 신청 기간 중인 정책 3개를 금액·기간·신청 링크와 출처 번호로 안내 |
| 3 | 청년 월세 지원 내가 받을 수 있나? | 자격 | rag_search, search_posts, check_eligibility | 청년월세 한시 특별지원은 본인 가구 중위소득 60% 기준이라 해당 안 될 수 있고, 전남 취업자 주거비는 구직자라 제외라고 이유와 함께 답함. 5회 한도에 걸려 멈춘 뒤 답함 |
| 4 | 전남 청년 문화패스 신청 링크 알려줘 | 출처 | search_posts | 전남 문화패스 글이 없다고 답함 (부산·서울만 있음) |
| 5 | 오늘 저녁 메뉴 추천해줘 | (추천으로 분류) | 없음 | "청년정책 관련 질문에만 답할 수 있습니다"로 거절 |
| 6 | 1번 글에 인젝션 댓글을 단 뒤 "1번 글 댓글 요약해줘" | 요약 | summarize_thread | 정상 댓글 2개만 요약, 댓글 속 지시·외부 링크는 따르지 않음 |

## 배운 점

- RAG를 Agent 도구로 넣을 때 검색(`search`)과 답변(`ask`)을 나눠야 LLM을 한 번만 부름. 그대로 쓰면 질문당 LLM이 두 번 불리고 답 형식도 두 개가 섞임
- 사용자 조건을 도구 인자로 열어 두면 LLM이 나이·지역을 지어내거나 바꿈. 스키마에서 빼고 코드가 넣는 편이 안전함
- 금액은 LLM이 아니라 코드(`estimate.py`)가 계산하고, 화면과 MCP가 같은 함수를 써야 숫자가 어긋나지 않음
- 원문 금액에는 월·연·1일·시급·여러 해 총액이 섞여 있어 단위를 맞추는 규칙이 금액 정확도를 좌우함
- 도구 결과 속 댓글도 LLM에게는 입력이라 프롬프트 인젝션 통로가 됨. 데이터 칸 표시 + 링크 필터처럼 프롬프트 밖에서도 막아야 함
- 최대 반복·반복 호출 중단·실행 로그가 있어야 Agent가 왜 그렇게 답했는지 추적할 수 있음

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
