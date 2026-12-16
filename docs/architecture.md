# 아키텍처

> **한눈에**
> - Docker compose 서비스 3개: `web`(화면·API·Agent), `mcp`(tool 6개), `collector`(30분 수집)
> - 셋이 같은 SQLite·Chroma 볼륨을 씀: collector가 쓰고, web과 mcp는 주로 읽음
> - 질문 처리: Agent(Gemini가 판단) → RAG(의미 검색) 또는 MCP tool(정확한 값·집계)

## 기술 스택

| 영역 | 선택 | 비고 |
| --- | --- | --- |
| Frontend | HTML + CSS + JavaScript (Jinja 템플릿) | fetch로 API 호출 |
| Backend | Flask | `app/` |
| Database | SQLite (SQLAlchemy ORM) | `db/`. `DATABASE_URL`로 PostgreSQL 이전 가능 |
| Vector Store | Chroma (cosine) | Docker 볼륨 `chroma-data` |
| LLM | Gemini `gemini-3.5-flash-lite` (google-genai 직접 호출) | 답변, 번역, 감성 분류, Agent |
| 임베딩 | Gemini `gemini-embedding-2`, 768차원 | 바꾸면 전체 재색인 |
| MCP | 공식 Python SDK v2 (`MCPServer`, Streamable HTTP) | `mcp_server/` |
| 스케줄러 | APScheduler | `collector/scheduler.py`, 30분 |

## 서비스 구성

```mermaid
flowchart LR
    U[브라우저] -->|:5000| W[web<br/>Flask + Agent]
    W -->|MCP over HTTP<br/>http://mcp:8000/mcp| M[mcp<br/>tool 6개]
    W --> G[(Gemini API)]
    M --> G
    M --> X[(업비트 API)]
    W --> X
    C[collector<br/>30분마다] --> R[(RSS 3곳)]
    C --> G
    subgraph 공유 볼륨
        DB[(SQLite<br/>db-data)]
        V[(Chroma<br/>chroma-data)]
    end
    C -->|쓰기| DB
    C -->|쓰기| V
    W --> DB
    W --> V
    M --> DB
    M --> V
```

## 데이터 흐름

```text
[collector, 30분마다]
  RSS 3곳 → 정규화(300자 발췌, KST) → URL 기준 중복 제거 → posts 저장 (sentiment_status=pending)
  → sentiment/: Gemini 1번 호출(10건 묶음)로 한국어 번역 + 호재/악재/중립 + 이유
  → rag/index: 바뀐 chunk만 임베딩 → Chroma

[web]
  화면: 홈 뉴스룸 · 상세 · 작성 · 시세
  AI 도우미 / AI로 점검 → POST /api/agent/run
    → agent/: Gemini가 tool 선택 → 우리 루프가 검사·실행·기록
        ├ ask_board (로컬 tool) → rag/  의미 질문 ("ETF 관련 뉴스 알려줘")
        └ MCP tool → mcp_server/       정확한 값·집계 ("BTC 지금 얼마?", "이번 주 호재 비율")
```

## RAG / MCP / Agent 역할

| 구성 | 언제 쓰나 | 예시 |
| --- | --- | --- |
| RAG (`rag/`) | 뜻으로 찾아야 할 때. 답에 출처(게시글 ID, 제목) | "거래소 해킹 관련 소식 정리해줘" |
| MCP tool (`mcp_server/`) | 정확한 값, 필터, 집계 | `get_price`, `get_sentiment_stats` |
| Agent (`agent/`) | 요청을 보고 위 둘 중 무엇을 몇 번 쓸지 정함 | "AI로 점검": 중복 검사 → 상세 확인 → 제목·태그 제안 |

## 과제 요구사항 대응표

### 게시글 데이터

과제 필드는 그대로 두고, 코인 피드에 필요한 필드를 더함. 전체 컬럼은 [db/README.md](../db/README.md).

| 과제 필드 | 우리 서비스에서 | 추가 필드 | 의미 |
| --- | --- | --- | --- |
| id | 게시글 ID | `summary` | 번역된 300자 발췌 |
| title | 번역된 기사 제목 또는 사용자 글 제목 | `title_original`, `summary_original` | 번역 전 원문 |
| body | 수집 글은 발췌문 (전문 저장 안 함) | `sentiment`, `sentiment_status`, `sentiment_reason` | 호재/악재/중립, 분류 상태, AI 판단 이유 |
| author | 수집 글은 `collector`, 사용자 글은 입력한 이름 | `source`, `source_url` | 출처 이름, 원문 링크 |
| tags | 주제 태그 (`ETF` 등, RSS 분류 포함) | `coins` | 관련 코인 심볼 |
| comments | 사용자 댓글 | `reaction_bullish`, `reaction_bearish` | 호재/악재 반응 수 |
| created_at | 기사 발행 시각 또는 작성 시각 (KST) | | |

### 필수 API

| Method | Path | 역할 | 코드 |
| --- | --- | --- | --- |
| GET | /api/posts | 목록 (`?coin=`, `?tag=`, `?limit=`) | `app/routes/api.py` |
| GET | /api/posts/<id> | 상세 + 댓글 | `app/routes/api.py` |
| POST | /api/posts | 사용자 글 작성 | `app/routes/api.py` |
| POST | /api/posts/<id>/comments | 댓글 작성 | `app/routes/api.py` |
| POST | /api/rag/ask | 뉴스 기반 질의응답 | `rag/service.py` |
| POST | /api/agent/run | 자연어 요청 → Agent | `agent/service.py` |
| (추가) POST | /api/posts/<id>/reactions | 호재/악재 반응 | `app/routes/api.py` |
| (추가) GET | /api/market/tickers | 업비트 시세 | `app/market.py` |

### 필수 화면

| 과제 화면 | 우리 서비스 |
| --- | --- |
| 게시글 목록 | 홈 뉴스룸 (비율 막대, 주요 소식, 탭, 코인 선택, 20개 + 더보기) |
| 게시글 상세 | 번역 본문, 원문 링크, 분류 이유, 반응, 댓글, "요약 보기" |
| 게시글 작성 | 사용자 분석글 작성 + "AI로 점검" |
| AI 도우미 | 오른쪽 아래 팝업 챗봇 (답변, 참고 글, 사용한 tool) |

### MCP tool (과제: 최소 3개)

| Tool | 과제 목록에 있음 | 역할 |
| --- | --- | --- |
| `search_posts` | O | 키워드, 코인, 태그, 감성, 기간으로 검색 |
| `get_post` | O | ID로 본문과 댓글 조회 |
| `suggest_tags` | O | 기존 태그와 코인 추천 |
| `detect_duplicate` | O | 새 글과 비슷한 기존 글 찾기 |
| `get_price` | 추가 | 업비트 원화 현재가, 등락률 |
| `get_sentiment_stats` | 추가 | 기간별 호재/악재/중립 개수와 비율 |

- 과제 목록의 `summarize_thread`는 만들지 않음 → Agent(Gemini)가 `get_post` 결과를 직접 요약 (tool 안에서 LLM을 또 부르지 않기, 무료 한도 절약). 근거: [mcp/README.md](mcp/README.md)
- 모든 tool: 입력 검증, 오류 응답, 호출 로그 (`logs/mcp_tools.jsonl`)

### Agent 요청 유형

| 과제 요청 유형 | 예시 | 주로 쓰는 tool |
| --- | --- | --- |
| 게시판 질문 답변 | "ETF 자금 유입 관련 뉴스 찾아줘" | `ask_board`(RAG), `search_posts` |
| 중복 글 확인 | "이 분석글 새로 올려도 될까?" | `detect_duplicate` → `get_post` |
| 글쓰기 보조 | "제목과 태그 추천해줘" | `suggest_tags` |
| 댓글 요약 | "이 글 댓글 흐름 정리해줘" | `get_post` |
| 운영자 보조 | "과열되거나 논쟁 심한 댓글 있어?" | `get_post` |
| 주간 리포트 | "이번 주 많이 나온 코인과 호재/악재 비율" | `get_sentiment_stats`, `search_posts` |
| (추가) 시세 질문 | "BTC 지금 얼마야?" | `get_price` |

- 안전장치: 최대 6라운드, 같은 tool + 같은 입력 반복 차단, 실패 이유를 답변에 반영, 사용한 tool 표시, 실행 로그(`logs/agent_runs.jsonl`). 상세: [agent/README.md](agent/README.md)

### 통합 시나리오: "AI로 점검"

1. 작성 화면에 초안 입력 → "AI로 점검"
2. `detect_duplicate`(RAG 검색 재사용) + `suggest_tags` (+ 초안에 가격이 있으면 `get_price`)
3. 가장 비슷한 글을 `get_post`로 상세 확인
4. 결과: 중복 가능성, 관련 글, 새 글/기존 글 제안, 개선된 제목, 추천 태그, 시세 확인, 사용한 tool
5. "제목에 적용", "태그에 적용" 버튼으로 반영 → 사용자가 저장

- 실제 실행 결과: [README 10절](../README.md#10-통합-시나리오-실행-결과)
