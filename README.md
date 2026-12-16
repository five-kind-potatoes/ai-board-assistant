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
- **AI Agent:** `#/agent` 탭에 질문만 입력하면 LLM이 생각→행동→판단 루프로 읽기 도구(`get_study_status`·`study_concept`·`rag_brief`)를 스스로 골라 학습 순서·복습 방법·노트 근거 안내를 짧은 불렛으로 답하고, 이번 실행의 도구 결과에 나온 Notebook 중 가장 관련 높은 하나로만 '바로 학습하러 가기' 버튼을 만든다(나머지는 작은 '답변 근거 Notebook' 목록). 단계별 생각·행동·관찰·판단 기록은 기본 접힌 개발자용 영역에 두고 오류·근거 부족을 보인다(`POST /api/agent/run`, 저장하지 않음, 프로토타입).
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
| **Agent** | 독립 `#/agent` 탭(`/api/agent/run`); 학습 가이드·작성 점검 통합은 예정 | 요청에 따라 RAG 검색과 도구 호출을 선택·조합해야 학습 순서·복습 제안처럼 여러 단계의 요청을 처리할 수 있다. **생각→행동→판단 루프 프로토타입**(키워드 분류 없음, 도구 최대 3회·AI 응답 최대 4번·같은 도구·입력 재호출 차단·형식 오류/알 수 없는 도구 거절·실패 반영·실행 로그 `instance/agent-runs.jsonl`(run_id 포함); LLM 호출 시도마다 Mongo `agent_llm_calls`에 시각·run_id·단계·시도·모델·결과·오류 분류·HTTP 코드·짧은 오류 메시지·소요 ms만 기록(본문 없음, 정리 정책 없음), 503·429·timeout·연결 오류만 1초·2초 뒤 최대 2번 재시도(실행 90초 상한), 최근 분포는 `.venv/bin/python scripts/agent_llm_stats.py [시간]`(읽기 전용); 중복 확인·글쓰기 보조는 사용자 결정으로 제외, 과제 4유형 요건은 미충족); 기존 AI 제안 기능을 Agent 실행으로 표시하지 않는다. |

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

- **남은 과제:** Agent 학습 가이드 통합 여부, 과제 Agent 4유형·작성 화면 통합 시연(현재 미충족), 게시글 seed 데이터 30개, 브라우저 통합 시연, 테스트 질문 5개 실측 결과·회고. 결과가 없는 항목을 완료로 표시하지 않는다.
- **상세 자료:** [과제 요구사항](docs/ASSIGNMENT.md) · [서비스 기획](docs/PLAN.md) · [아키텍처·API·데이터 구조](docs/ARCHITECTURE.md) · [남은 작업](docs/TODO.md)
- **한계:** 로그인 없는 로컬 데모이며, AI 답변·학습 점수는 정확성이나 숙달을 보장하지 않는다.
