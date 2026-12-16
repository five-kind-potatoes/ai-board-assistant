# MCP 구현 정리

> **한눈에**
> - 공식 MCP SDK v2(`MCPServer`)로 읽기 전용 tool 6개, `mcp` 컨테이너에서 Streamable HTTP로 제공
> - 입력 검증 두 겹(스키마 + 업무 규칙), 실패는 결과로 `{error, message}`, 모든 호출을 `logs/mcp_tools.jsonl`에 1줄씩
> - tool 안에서 LLM을 부르지 않음 (요약은 Agent가 직접)

## 1. 한 줄 개념

- **MCP 서버**: tool 목록을 가진 프로그램. 우리 서버 = `mcp_server/server.py`.
- **tool**: 설명(description)과 입력 스키마(JSON Schema)가 붙은 평범한 함수. 파이썬에서는 docstring과 타입 힌트가 그대로 설명과 스키마가 됩니다.
- **클라이언트**: tool을 부르는 쪽. Agent(`agent/`)가 `list_tools`로 목록·스키마를 받아 Gemini에 넘기고, Gemini가 고른 tool을 `call_tool`로 실행합니다.
- **transport**: 둘 사이의 통로. 우리는 **Streamable HTTP**(`http://mcp:8000/mcp`)를 씁니다. 테스트는 네트워크 없이 서버 객체에 바로 연결(in-process)합니다.

```text
Agent(Gemini tool calling) ──MCP(HTTP)──▶ mcp 컨테이너 ─▶ SQLite / Chroma / 업비트
                                                │
                                                └─▶ logs/mcp_tools.jsonl (호출 1번 = 1줄)
```

## 2. 결정 사항 (2026-12-14 J 승인)

| 항목 | 결정 | 이유 |
| --- | --- | --- |
| tool | 읽기 전용 6개 | 과제 요청 유형 6가지 + 시세 질문을 덮음. 쓰기는 사용자가 직접 |
| LLM을 부르는 tool | 없음 (`summarize_thread` 제외) | Agent가 이미 LLM이라 `get_post` 결과를 직접 요약하면 됨. 무료 한도 절약 |
| SDK | 공식 `mcp` 2.3 (`MCPServer`) | v1의 `FastMCP`가 v2에서 `MCPServer`로 이름이 바뀜. 인터넷 예제 대부분이 v1이라 주의 |
| transport | Streamable HTTP, compose `mcp` 서비스 | 서버가 계속 떠 있어 매번 시작 비용이 없음. Inspector로도 직접 확인 가능 |
| 중복 기준 | 유사도 0.85↑ high, 0.75↑ medium, 0.68↑ 관련 글 | 임시값. 실제 뉴스로 다시 측정 예정 |

## 3. 요청 유형별로 쓰는 tool

| 과제 요청 유형 | tool |
| --- | --- |
| 게시판 질문 답변 | RAG(`/api/rag/ask`), 조건 검색은 `search_posts` |
| 중복 글 확인 | `detect_duplicate` → `get_post` |
| 글쓰기 보조 | `suggest_tags` (+ Agent가 제목 다듬기) |
| 댓글 요약 | `get_post` → Agent가 요약 |
| 운영자 보조 | `get_post` → Agent가 논쟁 판단 |
| 주간 리포트 | `get_sentiment_stats`, `search_posts` |
| (추가) 시세 질문 | `get_price` |
| "AI로 점검" | `detect_duplicate` → `get_post` → `suggest_tags` (가격이 적혀 있으면 `get_price`) |

## 4. 입력 검증: 두 겹

1. **스키마 (SDK가 자동)**: `Annotated[int, Field(ge=1, le=20)]`, `Literal["bullish", ...]`, `max_length` 등.
   스키마에 들어가므로 **LLM도 제약을 보고** 호출합니다. 어기면 SDK가 tool 함수를 부르기 전에 거절합니다.
2. **업무 규칙 (직접, `validation.py`)**: 날짜 형식·순서, 최대 31일, 코인 별칭 → 기호, 지원 코인 목록, 공백 뺀 글자 수, 키워드 5개까지.

## 5. 오류 형식

tool 실패는 MCP의 "프로토콜 오류"가 아니라 **결과**(`is_error=True`)로 돌려줍니다. 그래야 LLM이 이유를 읽고 대처할 수 있습니다.

```json
{"error": "invalid_input", "message": "date_from(2026-12-11)이 date_to(2026-12-01)보다 늦습니다."}
```

| code | 언제 | Agent가 할 일 |
| --- | --- | --- |
| `invalid_input` | 스키마나 업무 규칙 위반 | 입력을 고쳐 다시 호출 |
| `not_found` | 없는 글 ID, 없는 tool | 검색으로 ID 확인 |
| `upstream_unavailable` | 업비트·Gemini·색인 문제 | 반복하지 말고 실패 이유를 답변에 |
| `rate_limited` | 우리 한도 또는 Gemini 429 | 잠시 뒤, 또는 답변에 안내 |
| `internal` | 예상 못 한 오류 | 내용은 로그에만 (밖으로는 일반 문장) |

예상 못 한 예외(버그)의 내용은 호출한 쪽에 보내지 않습니다. SDK가 일반 문장으로 바꾸고, 실제 예외는 우리 로그의 `detail`에만 남습니다.

## 6. 호출 로그

`LoggedMCPServer.call_tool`(server.py)이 모든 호출이 지나가는 한 곳이라 여기서 기록합니다.
스키마 검증에서 떨어진 호출, 없는 tool 이름도 빠지지 않습니다.

```json
{"ts": "2026-12-15T00:59:50.040+09:00", "call_id": "60c70be0e6ad", "tool": "get_post", "args": {"post_id": 999},
 "status": "error", "duration_ms": 14, "error_code": "not_found", "error_message": "999번 게시글이 없습니다. ..."}
```

긴 인자(초안 본문)는 200자로 잘라 기록합니다.

## 7. 한계와 다음 할 일

- 중복 기준 0.85/0.75는 가짜 임베딩 테스트와 감으로 정한 값입니다. 실제 뉴스로 "같은 사건 다른 기사" 쌍을 모아 다시 재야 합니다.
- `detect_duplicate`는 제목 + 본문 앞 500자만 비교합니다 (RAG 질문 길이 제한). 긴 글의 뒷부분 차이는 못 봅니다.
- `suggest_tags`는 게시판에 이미 있는 태그만 추천합니다. 수집 글 태그는 RSS 분류(영문 포함)라 들쭉날쭉합니다.
- `search_posts` 키워드는 단순 포함(LIKE) 검색이라 "비트코인"으로 "BTC"만 적힌 글은 못 찾습니다 (코인은 `coin` 인자로).
- 성공 결과 텍스트는 SDK가 들여쓰기한 JSON이라 토큰이 조금 더 듭니다. Agent는 `structured_content`를 쓰면 됩니다.
- 인증이 없습니다. 그래서 포트를 `127.0.0.1`에만 열었습니다. 쓰기 tool을 추가하려면 먼저 인증이 필요합니다.
