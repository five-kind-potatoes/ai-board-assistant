# Agent 구현 정리

> **한눈에**
> - 판단(어떤 tool을 쓸지)은 Gemini, 실행·감시·기록은 우리 코드 (수동 function calling)
> - 안전장치: 최대 6라운드, 같은 호출 차단, 허용 목록, 근거 없는 숫자 검증, 실행 로그
> - 실제 Gemini 8문항 모두 정상, 유형 분류 8/8 ([docs/tests/agent](../tests/agent/README.md))

## 1. 한 줄 개념

- **Agent** = LLM이 "다음에 무엇을 할지"를 고르고, 코드가 그것을 실행하는 반복(루프).
- 우리 Agent는 **판단은 Gemini, 실행·감시·기록은 우리 코드**로 나눴습니다 (수동 function calling).
- tool은 MCP 서버의 6개 + 웹 안의 로컬 tool 2개(`ask_board` = RAG, `reply_out_of_scope` = 범위 밖)입니다.

```text
POST /api/agent/run
  └ service.py: 입력 검사 → 분당 제한 → MCP 연결(list_tools) → runner
      runner.py 루프 (최대 6라운드)
        ① Gemini: tool 고르기 (한 라운드에 여러 개 가능)
        ② 검사: 허용된 tool? 같은 호출 반복? 범위 밖?
        ③ 실행: MCP call_tool 또는 로컬 함수 → 결과 줄이기(trim)
        ④ 오류: 복구 가능 → Gemini에 이유 전달(1번만) / 치명적 → 즉시 중단
        ⑤ tool 호출 없이 답하면 → verify.py 검증 → 끝
  └ 실행 로그 logs/agent_runs.jsonl, 대화 기록(최근 5턴)
```

## 2. 결정 사항 (2026-12-15~16 J 승인)

| # | 항목 | 결정 | 이유 |
| --- | --- | --- | --- |
| 1 | 루프 | 수동 function calling (SDK 자동 호출 끔) | 안전장치가 모두 루프 안에 있어서, 루프가 우리 코드에 보여야 넣고 설명·테스트할 수 있음 |
| 2 | 분류 | 화면이 아는 유형은 화면이 정함(작성 화면 → `check_draft`, 상세 화면 → `post_id`). 챗봇 자유 질문은 별도 분류 호출 없이 **첫 tool 선택이 곧 분류** | Gemini 호출 1번 절약. 최종 JSON의 `request_type`으로 댓글 요약/운영자 보조처럼 같은 tool을 쓰는 유형을 구분 |
| 3 | 안전 | tool 설명에 "언제 쓰고 언제 쓰지 말지"를 구체적으로, 서버 검증, 허용 목록 밖 tool은 코드가 거절 | LLM은 믿지 않고 코드가 막음 |
| 4 | 오류 | `invalid_input`, `not_found`, `not_allowed`는 Gemini에 이유를 1번 돌려줌. `upstream_unavailable`, `internal`, `rate_limited`는 즉시 중단 + 고정 문장 + 실패 이유 | 다시 해도 같은 오류에 무료 한도를 쓰지 않음 |
| 5 | 한도 | 최대 6라운드, 같은 tool+같은 인자 차단, 병렬 호출은 1라운드, 결과는 필요한 필드만 | 무한 반복 방지, 입력 토큰 절약 |
| 6 | 검증 | 최종 답변의 숫자가 tool 결과·사용자 입력에 없으면, 또는 필수 tool을 안 불렀으면 고정 문장으로 중단 (재시도 없음) | 지어낸 가격 방지. 재시도는 한도를 씀 |
| 7 | 로그 | `logs/agent_runs.jsonl`, 실행 1번 = 1줄 | 실패한 질문을 그대로 테스트로 만들 수 있게 |
| 8 | RAG | 로컬 tool `ask_board` → `RagService.ask` 그대로 | 인용 검증·인젝션 방어·캐시 재사용. 출처에 작성일을 붙여 "과거 글"임을 표시 |
| 9 | 기록 | 세션마다 최근 5턴(질문 + 최종 답변 500자), 30분, 메모리 | tool 결과는 넣지 않음 (옛 시세 섞임 방지, 토큰 절약) |

## 3. 요청 유형과 tool

| 유형 (`request_type`) | 예시 | 주로 쓰는 tool |
| --- | --- | --- |
| `board_qa` 게시판 질문 답변 | "ETF 자금 유입 관련 뉴스 알려줘" | `ask_board`, `search_posts` |
| `duplicate_check` 중복 글 확인 | "이 내용 새 글로 올려도 될까? …" | `detect_duplicate` → `get_post` |
| `writing_help` 글쓰기 보조 | "이 글 태그 추천해줘: …" | `suggest_tags` |
| `comment_summary` 댓글 요약 | (상세 화면) "이 글 댓글 흐름 정리해줘" | `get_post` |
| `moderation` 운영자 보조 | (상세 화면) "논쟁 심한 댓글 있어?" | `get_post` |
| `weekly_report` 주간 리포트 | "이번 주 호재/악재 비율" | `get_sentiment_stats`, `search_posts` |
| `price` 시세 | "BTC 지금 얼마야?" | `get_price` |
| `check_draft` AI로 점검 | 작성 화면 버튼 | `detect_duplicate` + `suggest_tags` → `get_post` (→ `get_price`) |
| `other` 범위 밖 | "안녕", "뭐 사야 돼?" | `reply_out_of_scope` (Gemini 1번으로 끝) |

## 4. 응답 형식

```json
{"run_id": "a1b2c3d4e5f6", "status": "ok", "reason": null,
 "request_type": "price", "request_type_label": "시세 질문",
 "answer": "BTC는 지금 140,250,000원입니다.", "posts": [],
 "check": null, "used_tools": ["get_price"], "failure": null, "rounds": 1, "duration_ms": 1630}
```

- `status`: `ok` | `stopped`. 멈춰도 HTTP 200이고 `answer`에 고정 문장이 들어 있어 화면은 그대로 보여 주면 됩니다.
- `reason`: `max_iterations`, `repeated_call`, `tool_error`, `verification_failed`, `llm_error`, `rate_limited`, `out_of_scope`
- `failure`: 멈추게 한 원인 `{tool, error, message}` (tool 실패 이유가 답변에도 붙음)
- `check` ("AI로 점검"만): 중복 수준·관련 글·추천 태그는 **tool 결과에서 코드가** 가져오고, 제목·제안 이유만 Gemini가 씀

## 5. 한계

- 실제 Gemini 확인은 8문항 1회분입니다 (2026-12-16, 1차에서 찾은 문제 6개를 고친 뒤 2차 8/8 정상). 질문 종류가 늘면 다시 확인해야 합니다.
- 숫자 검증은 "근거에 있던 숫자인가"만 봅니다. 숫자를 다른 코인에 잘못 붙이는 실수는 못 잡습니다. 10 이하 정수는 검사하지 않습니다.
- 반복 차단은 "같은 tool + 완전히 같은 인자"만 봅니다. 인자를 조금씩 바꾸는 반복은 최대 6라운드에서 멈춥니다.
- 대화 기록은 메모리에 있어서 서버를 다시 켜면 사라지고, 서버 프로세스가 여러 개면 서로 공유하지 않습니다.
- MCP 연결은 요청마다 새로 엽니다 (단순함 우선). 느리면 연결 재사용을 검토합니다.
