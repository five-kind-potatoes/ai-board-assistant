# ai-board-assistant

## 서비스 개요

- **주제:** Markdown 학습 노트를 모아 탐색하고 복습하는 로컬 AI 게시판.
- **배경:** 지식 습득이 너무 쉬운 시대. 공부했다고 믿고 있는 내용 중 실제 **내 지식은 얼마나 될까?** 쌓인 노트에서 예전에 공부한 내용을 찾고 서로 연결하기 어렵다.
- **목적:** 관련 노트를 찾아 읽고, 퀴즈 기록으로 다시 볼 내용을 확인한다. 점수를 올리기 위해 서술형 문답을 반복하고 개념을 숙지하게 된다. AI의 판단과 점수는 노트 전체의 숙달을 증명하지 않는다.
- **화면 용어:** Notebook=게시글, Sticky Memo=댓글 형식 추가 글, Page Flags=태그. 내부 API·DB 필드는 `posts`·`comments`·`tags`를 쓴다.

## 제공 기능

- **노트 관리:** Markdown 노트 작성·수정·검색, Sticky Memo, 이미지 첨부. AI가 제목·태그·내용 수정을 *제안*하며 적용·저장은 사람이 결정한다.
- **탐색:** 목록의 의미 검색·태그 필터, 내용 유사도로 연결한 홈 노트 그래프.
- **학습 가이드:** 태그별 노트 그래프, 구간별 퀴즈, 퀴즈 기록 기반 학습 상태·다음 학습 안내.
- **AI Agent(미리보기):** `#/agent` 탭에서 학습 순서·공부 방법·노트 근거 질문·중복 확인·글쓰기 보조 요청을 RAG·MCP 읽기 도구로 처리하고 사용 도구·실행 로그·오류를 보인다(`POST /api/agent/run`, 저장하지 않음).
- **AI 설명:** 노트 상세의 일반 개념 설명은 노트 근거 답변과 다르다. 노트 출처를 붙이는 RAG 답변은 API로 제공하지만 질문 화면은 현재 없다.

## 서비스 아키텍처

```mermaid
flowchart LR
    Browser["브라우저<br/>HTML·CSS·JavaScript"] -->|"fetch / HTTP JSON"| Flask["Flask 앱 서버<br/>게시글·학습·RAG API"]
    Host["외부 MCP 호스트"] -->|"MCP JSON-RPC / stdio"| MCP["별도 MCP 서버<br/>FastMCP"]
    MCP -->|"로컬 HTTP JSON"| Flask
    Flask --> Mongo[("MongoDB<br/>노트·학습 기록")]
    Flask --> Chroma[("로컬 Chroma<br/>노트 검색 벡터")]
    Flask --> Files[("로컬 파일<br/>업로드 이미지")]
    Flask -->|"Embedding·답변 생성 API"| Gemini["Gemini"]
```

- **서버 구조:** 브라우저와 MCP 서버는 같은 Flask API를 사용한다. MCP 서버는 DB·Chroma·Gemini에 직접 접근하지 않는다.
- **기술 스택:** Flask·MongoDB·Chroma, Gemini embedding/LLM, HTML·CSS·JavaScript(`fetch`). 본문 표시는 Markdown·KaTeX·Mermaid를 사용한다.

## RAG · MCP · Agent 적용

| 기술 | 적용 위치 | 적합한 이유·현재 상태 |
|---|---|---|
| **RAG** | 노트·Sticky Memo를 나눠 Gemini embedding으로 Chroma에 색인 → 목록 의미 검색, 출처 있는 노트 근거 답변 API | 저장된 노트 중 관련 내용을 찾아 답변의 근거와 출처를 제한할 수 있다. 관련 조각이 없으면 근거 부족을 반환한다. **구현됨**(답변 화면은 없음). |
| **MCP** | 별도 stdio 서버의 `save_markdown_note`, `search_notes`, `get_study_status` → Flask HTTP API | 외부 AI 호스트에 노트 저장·검색·학습 상태 조회를 호출 가능한 도구로 제공하면서 웹과 같은 서버 로직을 재사용한다. **도구 3개 구현됨**; 외부 호스트 연결은 미확인. |
| **Agent** | 독립 `#/agent` 탭(`/api/agent/run`); 학습 가이드·작성 점검 통합은 예정 | 요청에 따라 RAG 검색과 도구 호출을 선택·조합해야 학습 순서 제안이나 중복 글 점검처럼 여러 단계의 요청을 처리할 수 있다. **독립 미리보기 구현**(최대 3단계·중복 호출 차단·실패 반영·실행 로그 `instance/agent-runs.jsonl`); 기존 AI 제안 기능을 Agent 실행으로 표시하지 않는다. |

## 실행과 확인

- **준비:** Python 3, MongoDB, Gemini API 키. 화면 자동 테스트에는 Node.js가 필요하다.
- **설정:** `.env.example`을 `.env`로 복사하고 `GEMINI_API_KEY`를 입력한다. 기본 MongoDB 주소는 `mongodb://127.0.0.1:27017`; 키가 없으면 AI·색인 기능을 사용할 수 없다.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
# MongoDB를 실행하고 .env의 GEMINI_API_KEY를 설정한다.
# 최초 색인/재색인 시 서버를 끈 상태에서:
.venv/bin/flask --app board rag-reindex
.venv/bin/python run.py  # http://127.0.0.1:5001
```

- **MCP:** Flask 서버를 먼저 켠 뒤 별도 프로세스로 `.venv/bin/python -m board.mcp_server`를 실행한다(stdio).
- **테스트:** `.venv/bin/python -m pytest` 및 `node --experimental-vm-modules --test --test-concurrency=1 tests/*.test.cjs`. MongoDB 통합 테스트는 `TEST_MONGO_URI`를 지정해야 실행된다.
- **주의:** `rag-reindex`와 실행 중인 Flask 서버가 같은 Chroma 폴더를 동시에 열지 않는다. 기존 MongoDB 데이터·컨테이너를 덮어쓰지 않는다.

## 남은 범위와 문서

- **남은 과제:** Agent의 학습 가이드·작성 화면 통합, 게시글 seed 데이터 30개, 브라우저 통합 시연, 테스트 질문 5개 실측 결과·회고. 결과가 없는 항목을 완료로 표시하지 않는다.
- **상세 자료:** [과제 요구사항](docs/ASSIGNMENT.md) · [서비스 기획](docs/PLAN.md) · [아키텍처·API·데이터 구조](docs/ARCHITECTURE.md) · [남은 작업](docs/TODO.md)
- **한계:** 로그인 없는 로컬 데모이며, AI 답변·학습 점수는 정확성이나 숙달을 보장하지 않는다.
