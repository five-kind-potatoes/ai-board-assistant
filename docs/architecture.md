# 아키텍처

> 지금은 스캐폴딩 단계입니다. 아래는 목표 구조이고, 실제 구현 상태는 [roadmap.md](roadmap.md)에서 확인하세요.

## 기술 스택

| 영역 | 선택 | 비고 |
| --- | --- | --- |
| Frontend | HTML + CSS + JavaScript (Jinja 템플릿) | fetch로 API 호출 |
| Backend | Flask | |
| Database | SQLite (SQLAlchemy ORM) | `db/`. 나중에 PostgreSQL로 이전 가능하게 ORM 사용 |
| Vector Store | Chroma | 로컬 `chroma/` 폴더 (커밋 안 함) |
| LLM 연동 | google-genai (직접 호출) | Gemini 무료 API. RAG는 LangChain 없이 직접 구현 |
| 임베딩 | 한 모델로 고정 | 바꾸면 전체 재임베딩 필요 |
| 스케줄러 | APScheduler (예정) | 30분 주기 수집 |

## 전체 흐름

```text
[30분마다 수집 job]  collector/
  RSS·무료 뉴스 API → URL 기준 중복 제거 → LLM 번역·요약 → 호재/악재/중립 분류
  시세 API → prices 테이블
        │
        ▼
[저장]  db/ (SQLite: posts, comments, tags, post_tags, prices)
        │
        ├──▶ [색인]  rag/  게시글 → 문서 변환 → chunk → embedding → Chroma
        │
        ▼
[웹]  app/  홈 피드 · 상세 · 작성 · 댓글 · AI 도우미 팝업
        │
        ▼
[Agent]  agent/  요청 유형 분류 → RAG 또는 MCP tool 선택 → 실행 → 결과 확인 → 최종 답변
             ├── rag/         의미 질문 ("ETF 관련 뉴스 요약해줘")
             └── mcp_server/  정확한 값·집계 ("BTC 지금 얼마?", "오늘 호재 비율")
```

## RAG / MCP / Agent 역할 나누기

| 구성 | 언제 쓰나 | 예시 |
| --- | --- | --- |
| RAG (`rag/`) | 뜻으로 찾아야 할 때. 답에 출처(게시글 ID, 제목)를 붙입니다 | "거래소 해킹 관련 소식 정리해줘" |
| MCP tool (`mcp_server/`) | 정확한 값, 필터, 집계가 필요할 때 | `get_price("BTC")`, `get_sentiment_stats(period="today")` |
| Agent (`agent/`) | 요청을 보고 위 둘 중 무엇을 몇 번 쓸지 정할 때 | "AI로 점검": RAG로 유사글 → tool로 상세·시세 확인 → 제안 |

## 과제 요구사항 대응표

### 게시글 데이터 구조

과제의 필드는 그대로 두고, 코인 피드에 필요한 필드를 더합니다.

| 과제 필드 | 우리 서비스에서 | 추가 필드 | 의미 |
| --- | --- | --- | --- |
| id | 게시글 ID | `summary` | LLM이 만든 한국어 요약 |
| title | 번역된 기사 제목, 또는 사용자 글 제목 | `sentiment` | `bullish`(호재) / `bearish`(악재) / `neutral`(중립) |
| body | 번역·요약 본문 (원문 전문은 저장 안 함) | `source`, `source_url` | 출처 이름과 원문 링크 |
| author | 수집 글은 `collector`, 사용자 글은 입력한 이름 | `original_lang` | 원문 언어 |
| tags | 코인 심볼 + 주제 (`BTC`, `ETF`, `보안` …) | | |
| comments | 사용자 댓글 | | |
| created_at | 기사 발행 시각 또는 작성 시각 | `coins` | 관련 코인 심볼 (필터, 코인 칩) |
| | | `reactions` | 사용자 호재/악재 반응 수 |

테이블: `posts`, `comments`, `tags`, `post_tags`, `post_coins` (+ 시세 수집 때 `prices`). 컬럼은 [db/README.md](../db/README.md).

### 필수 API

| Method | Path | 역할 | 담당 폴더 |
| --- | --- | --- | --- |
| GET | /api/posts | 피드 목록 (태그·감성 필터 예정) | `app/routes/api.py` |
| GET | /api/posts/<id> | 상세 + 댓글 | `app/routes/api.py` |
| POST | /api/posts | 사용자 분석글 작성 | `app/routes/api.py` |
| POST | /api/posts/<id>/comments | 댓글 작성 | `app/routes/api.py` |
| POST | /api/posts/<id>/reactions | 호재/악재 반응 (과제 외 추가) | `app/routes/api.py` |
| POST | /api/rag/ask | 뉴스 기반 질의응답 | `rag/` |
| POST | /api/agent/run | 자연어 요청 → Agent | `agent/` |

### 필수 화면

| 과제 화면 | 우리 서비스 |
| --- | --- |
| 게시글 목록 | 홈 피드 (호재/악재 게이지, 시세, 카드 목록) |
| 게시글 상세 | 요약, 원문 링크, 댓글, AI 요약 버튼 |
| 게시글 작성 | 사용자 분석글 작성 + "AI로 점검" 버튼 |
| AI 도우미 | 오른쪽 아래 팝업 챗봇 (질문, 답변, 참고 게시글) |

### MCP tool (최소 3개)

| Tool | 과제 목록 | 역할 |
| --- | --- | --- |
| `search_posts` | O | 키워드, 태그(코인), 기간, 감성으로 검색 |
| `get_post` | O | ID로 본문과 댓글 조회 |
| `suggest_tags` | O | 제목·본문으로 코인/주제 태그 추천 |
| `detect_duplicate` | O | 새 글과 비슷한 기존 글 찾기 |
| `summarize_thread` | O | 글 + 댓글 흐름 요약 |
| `get_price` | 추가 | 코인 현재가, 변동률 (저장된 시세 기준) |
| `get_sentiment_stats` | 추가 | 기간별 호재/악재/중립 개수와 비율 |

모든 tool은 입력값 검증, 오류 응답, 호출 로그를 갖습니다.

### Agent 요청 유형

| 과제 요청 유형 | 우리 서비스 예시 | 주로 쓰는 것 |
| --- | --- | --- |
| 게시판 질문 답변 | "ETF 자금 유입 관련 뉴스 찾아줘" | RAG |
| 중복 글 확인 | "이 분석글 새로 올려도 될까?" | `detect_duplicate` |
| 글쓰기 보조 | "제목과 태그 추천해줘" | `suggest_tags` |
| 댓글 요약 | "이 글 댓글 흐름 정리해줘" | `get_post`, `summarize_thread` |
| 운영자 보조 | "과열되거나 논쟁 심한 댓글 있어?" | `get_post` + LLM 판단 |
| 주간 리포트 | "이번 주 많이 나온 코인과 호재/악재 비율" | `search_posts`, `get_sentiment_stats` |
| (추가) 시세 질문 | "BTC 지금 얼마야?" | `get_price` |

Agent 안전장치: 최대 반복 횟수, 같은 tool 같은 입력 반복 금지, tool 실패 이유를 답변에 반영, 사용한 tool 목록 표시, 실행 로그 저장 (`logs/`).

### 통합 시나리오: "AI로 점검"

1. 사용자가 작성 화면에 분석글 초안을 입력합니다. 예: "ETF 유입이 계속돼서 BTC가 1억 4천만 원 위에서 버틸 것 같습니다. 올려도 될까요?"
2. "AI로 점검" 버튼을 누릅니다.
3. Agent가 RAG로 비슷한 게시글을 찾습니다.
4. Agent가 `get_post`로 관련 글 상세를, `get_price`로 초안에 인용된 가격이 맞는지 확인합니다.
5. Agent가 중복 가능성, 관련 글 목록, 새 글/기존 글 댓글 제안, 개선된 제목, 추천 태그, 사용한 tool 목록을 보여줍니다.
6. 사용자가 제안을 참고해 저장합니다.
