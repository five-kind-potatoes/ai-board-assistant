# ai-board-assistant

Markdown 학습 노트를 모아 읽고 연결하며, 학습 상태를 확인하는 로컬 웹앱이다. 화면 용어는 **Notebook**(게시글·노트), **Sticky Memo**(댓글 형식 추가 글), **Page Flags**(태그)다(내부 필드·API 이름은 `posts`·`comments`·`tags` 그대로). **현재 게시판·RAG(목록 의미 검색 포함)·학습 가이드·MCP 도구 3개와 독립 Agent 미리보기(`#/agent`)를 구현했다. Agent의 기존 학습 가이드·작성 화면 통합 시연과 독립 검토는 남아 있다.** 서비스 이름은 미정이다.

- [과제 요구사항](docs/ASSIGNMENT.md) · [서비스 기획](docs/PLAN.md) · [남은 작업](docs/TODO.md)
- [아키텍처·페이지별 구조](docs/ARCHITECTURE.md) · [디자인 기준](docs/DESIGN.md) · [학습 가이드 UI](docs/LEARNING_GUIDE_UI.md) · [개념 상세](docs/CONCEPT_DETAIL_PLAN.md) · [RAG 테스트 기준](docs/RAG_TESTS.md)

## 1. 프로젝트 소개

노트 하나를 게시글 하나로 저장한다. 홈에서는 내용 유사도 연결을 따라 노트를 탐색하고, 노트 상세에서는 일반 개념을 AI에 물을 수 있다. 목록에서는 RAG 색인으로 뜻이 가까운 Notebook을 찾는다. 출처 있는 근거 답변 API(`/api/study/ask`)는 남아 있지만 이를 보이던 `노트 질문` 화면은 2026-12-16 제거했다([통합 계획](docs/PLAN.md#agent와-ai-도우미-통합--계획-미구현)). 학습 가이드는 퀴즈 기록으로 계산한 노트별 점수·상태, 다음 학습, 태그 그래프(태그 노드 클릭 시 그 태그의 노트 그래프)를 보여 준다. **AI 판단이나 점수가 노트 전체 숙달을 증명하지는 않는다.**

## 2. 사용 기술

| 영역 | 기술 |
|---|---|
| 화면·서버 | HTML·CSS·JavaScript(`fetch`), Flask |
| 저장 | MongoDB(게시글·학습 기록), 로컬 Chroma(RAG 벡터), 파일 폴더(업로드 이미지) |
| AI | Gemini `gemini-embedding-2`(768차원), `gemini-3.5-flash-lite` |
| 본문 표시 | markdown-it-py·Pygments, 로컬 KaTeX·Mermaid |

기술 선택의 이유와 파일별 역할은 [아키텍처](docs/ARCHITECTURE.md#1-기술-선택)에 정리했다.

## 3. 실행 방법과 환경 변수

Python 3, MongoDB, Node.js(화면 테스트용)가 필요하다. AI 기능은 Gemini API 키가 있어야 쓸 수 있다.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
# .env에 GEMINI_API_KEY를 설정하고 MongoDB를 실행한다.

# 처음 색인하거나 색인을 복구할 때만: 서버가 꺼진 상태에서 실행한다.
.venv/bin/flask --app board rag-reindex
# 성공 결과를 확인한 뒤 서버를 시작한다.
.venv/bin/python run.py
# 로컬 주소: http://127.0.0.1:5001
```

MongoDB가 없다면 별도 로컬 인스턴스를 준비한다. 예: `docker run -d --name ai-board-mongo -p 127.0.0.1:27017:27017 mongo:7`. **기존 같은 이름·포트의 컨테이너를 덮어쓰지 않는다.** 수동 `rag-reindex`와 실행 중인 서버가 같은 Chroma 폴더를 동시에 열지 않는다. 기존 note에 ID가 없어 수정·삭제가 안 된다면 `.venv/bin/flask --app board note-ids`를 한 번 실행한다.

| 환경 변수 | 기본값·용도 |
|---|---|
| `MONGO_URI`, `MONGO_DB_NAME` | `mongodb://127.0.0.1:27017`, `ai_board` |
| `GEMINI_API_KEY` | AI·색인 기능용 키(미설정 시 해당 기능 사용 불가) |
| `RAG_CHROMA_DIR`, `UPLOAD_DIR` | Flask `instance/chroma`, `instance/uploads`(Git 제외) |
| `RAG_MIN_SCORE` | `0.64`(RAG 조각별 근거): 데이터 확대 후 재검토할 값. 관심사 유사도용 `INTEREST_SIMILAR_MIN`은 관심사 기능과 함께 제거됨 |
| `RAG_EMBEDDING_MODEL`, `RAG_EMBEDDING_DIMENSIONS`, `RAG_CHAT_MODEL` | `.env.example`의 Gemini 모델·차원 기본값. embedding 모델/차원 변경 시 서버를 내리고 색인을 재생성 |
| `BOARD_API_URL`, `BOARD_API_TIMEOUT` | MCP 서버가 접속할 게시판 서버(로컬 http 원점만, 기본 `http://127.0.0.1:5001`)와 요청 제한 시간(초, 기본 120) |
| `TEST_MONGO_URI` | MongoDB가 필요한 테스트 실행 시에만 지정 |

**테스트:**

```bash
.venv/bin/python -m pytest
# MongoDB 통합 테스트까지 실행할 때(임시 테스트 DB 사용):
TEST_MONGO_URI=mongodb://127.0.0.1:27017 .venv/bin/python -m pytest
node --experimental-vm-modules --test --test-concurrency=1 tests/*.test.cjs
```

**MCP 도구(3개):** 게시판 서버(`.venv/bin/python run.py`)를 먼저 켠 뒤 `.venv/bin/python -m board.mcp_server`(stdio)를 실행한다. 도구 목록·저장 경로·오류 처리는 [8절](#8-mcp-tool-목록)과 [아키텍처 3절](docs/ARCHITECTURE.md#3-현재-소스-구조와-책임)을 따른다.

MongoDB 테스트는 `TEST_MONGO_URI`가 없으면 건너뛴다. 노트북은 [기본 게시판](notebooks/basic_board.ipynb)과 [RAG 흐름](notebooks/rag.ipynb)을 학습·관찰하는 용도이며 자동 테스트를 대신하지 않는다.

## 4. 웹 화면 설명

| 경로 | 화면과 기준 |
|---|---|
| `#/` | 노트 그래프(작은 점, 제목은 그 노드 호버·키보드 포커스 때 표시). 연결선은 본문 내용 유사도 추천이며, 점은 학습 점수 온도 색이지만 **점수 숫자는 없음**. 휠 확대·축소, Tab/Enter 이동 유지 |
| `#/list`, `#/posts/{id}` | Notebook 목록(의미 검색 + Page Flags pill, 둘을 함께 거름; 빈 결과·실패 안내, 실패 때 이전 목록 유지)과 Markdown 본문·Sticky Memo·AI 일반 설명. 설명을 확인한 뒤 AI Sticky Memo 초안을 저장할 수 있음 |
| `#/new`, `#/posts/{id}/edit` | 화면 높이 안 2열 작성·수정(왼쪽 본문·첨부, 오른쪽 제목·태그·수정 제안 상자·저장, 문서 스크롤 없이 내부 스크롤, 좁은 화면은 본문/검토 전환), 이미지 첨부와 AI 내용 점검 **제안**(새 글은 점검 때 제목·태그도 입력칸에 채움, 수정 화면은 내용 제안만). 제안 상자의 변경 카드에서 명시적으로 선택한 항목만 저장 전 초안에 적용하고 한 건씩 되돌릴 수 있음. 새 글은 본문만 쓴 뒤 `AI 점검하기`로 오른쪽 제목·태그 자리를 채우고(아직 저장 안 함) 고친 뒤 `최종 저장`해야 생성, AI 없이 `직접 입력`도 가능. 수정은 수동 제안 |
| `#/assistant` | 평균 학습 온도·다음 학습(기본은 전체 노트, 태그를 열면 그 태그의 노트만 기준), 태그 그래프(모든 태그가 노드, 같은 노트에 함께 붙은 태그만 선, 태그 온도 = 그 태그 노트 점수 평균). 태그를 누르면 같은 영역이 그 태그의 **전체 노트** 그래프로 바뀌고 `← 태그 그래프`로 돌아오면 전체 기준 복원. 점수는 호버·키보드 포커스 때만 표시 |
| `#/assistant/concepts/{id}` | 노트 구간별 퀴즈·기록·구간 상태·점수, 현재 노드와 **직접 연결된 노트만** 그리는 관련 그래프 |
| `#/agent` | 독립 Agent 미리보기: 요청 자동 분류 또는 5유형 선택, 질문·결과·참고 Notebook·도구·실행 로그·오류. 작성 화면과 별개이며 자동 저장하지 않음 |
| ~~`#/ask`~~ | 2026-12-16 제거(주소는 홈으로 처리). 근거 답변 API는 유지. (`#/settings` 학습 목적·관심사 화면도 제거됨) |

세 화면 공통 노드·레이블 기준은 [학습 가이드 UI](docs/LEARNING_GUIDE_UI.md#그래프-노드레이블-통일-2026-12-15), 페이지별 배치·데이터 기준은 [아키텍처 4절](docs/ARCHITECTURE.md#4-페이지별-구조와-기준)을 따른다.

## 5. API 목록

현재 구현된 HTTP 경로의 **개요**다. 요청·응답의 세부 필드와 상태 코드는 각 `board/*_api.py`, 검증 기준은 `board/posts_validation.py`에서 확인한다.

| 기능 | 경로(메서드) |
|---|---|
| 게시글·note | `/api/posts` (GET·POST), `/api/posts/search` (GET, 키워드·Page Flags·KST 기간; MCP `search_notes`용), `/api/posts/{id}` (GET·PUT·DELETE), `/api/posts/{id}/comments` (POST), `/api/posts/{id}/comments/{note_id}` (PUT·DELETE) |
| 업로드·AI 작성 제안 | `/api/uploads` (POST), `/uploads/{name}` (GET), `/api/editor/suggest` (POST) |
| 노트 질문·설명·검색 | `/api/rag/ask` (POST, 호환 경로), `/api/rag/search` (POST, 목록 의미 검색), `/api/rag/posts/{id}` (GET, 글별 색인 상태),  `/api/study/ask` (POST, 화면 없음·통합 계획), `/api/explain` (POST), `/api/explain/note-draft` (POST) |
| 그래프 | `/api/graph/links` (GET), `/api/graph/posts/<id>/links` (GET, 글 하나의 연결) |
| 학습 상태·개념 | `/api/study/status` (GET, 노트별 `tags` 포함), `/api/study/concepts/{id}` (GET), `/api/study/concepts/{id}/related-topics` (POST, 화면 미사용), `/api/study/concepts/{id}/summary` (POST, Notebook·Sticky Memo AI 요약, 저장 안 함·MCP용) |
| Agent 독립 미리보기 | `/api/agent/run` (POST, 질문·유형·선택적 Notebook ID; 결과·출처·사용 도구·단계 로그·실패; 저장 없음) |
| 퀴즈·판단 | `/api/study/quiz` (POST), `/api/study/checks` (POST), `/api/study/concepts/{id}/checks/{check_id}/retry` (POST) |

`/api/agent/run`은 같은 앱의 RAG HTTP 경로와 MCP 읽기 도구의 서버 HTTP 계약을 사용한다(MCP stdio 서버를 브라우저가 직접 호출하지 않음). 실행 로그는 질문 본문 없이 `instance/agent-runs.jsonl`에 저장한다(`AGENT_LOG_PATH`로 변경 가능). 오류 응답은 `{"error": {"code", "message"}}` 형태다.

## 6. 데이터 구조

- **`posts`:** 제목·Markdown 본문·태그·작성자·시각과 `comments` 배열을 한 문서에 둔다. 화면에서는 `comments`를 **note**라 부른다.
- **학습 기록:** `study_checks`(퀴즈 판단), `study_quiz_questions`(발급 질문 예약)는 게시글과 분리한다. 단일 점수는 과거 `interview` 기록을 내부 `RECORD_GOAL='interview'`로 읽는다(목적 선택 없음). 옛 `study_profile`은 더 읽거나 쓰지 않고 지우지도 않는다. 확인 기록은 RAG 근거로 색인하지 않는다.
- **검색·이미지:** Chroma에는 검색 조각 벡터를 두고, 이미지는 파일 폴더에 저장한다. 세부 필드는 [아키텍처 5·7절](docs/ARCHITECTURE.md#5-게시글note-데이터-형태)을 따른다.

## 7. RAG 구현 방식

게시글 제목·본문·태그·사람 작성자의 note를 구간별로 분할해 embedding하고 Chroma에 색인한다. 질문과 가까운 조각 상위 5개 중 유사도 `0.64` 이상인 **각 조각만** 답변 근거로 쓴다. 남은 조각이 없으면 LLM을 부르지 않고 근거 부족을 알린다. 글·note 변경 후 색인을 갱신하며, 수동 재색인은 서버를 내린 상태에서 실행한다. 기준값은 적은 글로 정해졌으므로 seed 노트 30개 이후 재평가가 필요하다. 자세한 규칙과 확인 범위는 [RAG 설계](docs/ARCHITECTURE.md#6-rag-설계--1차안)·[테스트 기준](docs/RAG_TESTS.md)을 참고한다.

## 8. MCP tool 목록

**구현 3개(2026-12-16, 독립 검증 전).** 세 도구 모두 실행 중인 게시판 서버의 HTTP만 부르고 MCP 프로세스가 Mongo·Chroma·Gemini를 직접 열지 않는다. 오류는 MCP `isError`와 `코드: 메시지`(`invalid_input`·`server_unavailable`·`timeout`·`not_found`·`…_failed`)로 알리고, 호출마다 `board.mcp` 로그(stderr)에 도구·상태·건수·시간만 남긴다(본문·검색어 미기록).

| 도구 | 입력 | 결과 |
|---|---|---|
| `save_markdown_note` | `markdown`(1~50,000자) | 웹과 같은 경로(AI 점검 → 저장)로 새 Notebook 저장, `index.status`(indexed·not_indexed·stale·unknown)·그래프 연결. 저장 응답을 못 받으면 재시도하지 않음(`save_unconfirmed`) |
| `search_notes` | `keyword`(제목·본문·Sticky Memo, 100자 이하), `page_flags`(모두 포함, 3개 이하), `date_from`·`date_to`(YYYY-MM-DD, KST, 양끝 포함), `limit`(정수 1~50, 기본 10; true·"5"·5.0은 변환 없이 거부). 조건 하나 이상 | 최신순 Notebook `id`·제목·Page Flags·작성일·Sticky Memo 수·발췌(200자)와 `total` |
| `get_study_status` | `notebook_id`(선택, 24자리) | 학습 가이드 형태: 전체 평균, Page Flags별 평균·상태 수(낮은 순), Notebook별 점수·상태(우선순위 순), 다음 학습·안내 문장. `notebook_id`면 구간 이해도, Sticky Memo 앞부분 발췌(요약 아님), 서버 AI 내용 요약 `summary`(`{available: true, generated_by: "ai", notebook, sticky_memos(없으면 null)}`, 본문 전체·최근 Sticky Memo 30개를 보내 LLM 1회, 저장 안 함). 요약 실패면 상태는 그대로 주고 `summary`는 `{available: false, error}`. `notebook_id`가 없으면 AI를 부르지 않는다 |

검증: `tests/test_mcp_tool.py`·`tests/test_mcp_read_tools.py`(실제 Flask HTTP + MCP 메모리 세션, 실패 경로는 요청 기록 가짜 HTTP 서버). 외부 MCP 호스트 연결은 확인하지 않았다.

## 9. Agent 처리 흐름

**미구현(계획만).** 공부 방법·Notebook 학습 순서 제안 중심의 4유형과 학습 가이드 `AI 도우미` 통합 경로를 [계획](docs/PLAN.md#agent와-ai-도우미-통합--계획-미구현)에 적었다. 요청 유형 4가지 이상, RAG/MCP 도구 선택, 반복 제한·실패 처리·사용 도구 표시가 남아 있다([과제](docs/ASSIGNMENT.md#9-agent-구현)). 설계를 구현 결과로 표시하지 않는다.

## 10. 통합 시나리오 실행 결과

**미실시.** 질문형 노트 초안 → AI로 점검 → 유사 글 검색·MCP 상세 조회 → 제안 확인 → 저장의 실제 브라우저 결과를 구현 후 기록한다.

## 11. 테스트 질문 5개와 결과

**미실시.** 실제 질문·응답·사용 도구·근거 부족 여부를 검증한 뒤 다섯 건을 기록한다. 지금은 예시 결과로 채우지 않는다.

## 12. 구현하며 배운 점

**최종 회고 전.** 구현·검증에서 실제로 확인한 학습 내용만 작성한다.

## 13. 한계점과 개선 아이디어

- **데이터·검증:** 직접 작성한 seed 게시글 30개와 그 데이터로 RAG 기준 재평가가 남았다. 실제 Gemini 판단 품질과 사용자 시각 확인은 자동 테스트와 별개다.
- **권한:** 로그인 없는 로컬 데모다. 글·note ID를 알면 수정·삭제할 수 있고 삭제 복구 기능은 없다.
- **이미지:** 업로드 후 글에 넣지 않은 파일이나 삭제된 글이 가리키던 파일은 자동 정리되지 않는다.
- **Mermaid:** 다이어그램을 SVG 이미지로 표시하므로 그림 안의 텍스트 선택·클릭이 안 되고, 원문 스타일 지시는 기본 테마보다 우선할 수 있다.
