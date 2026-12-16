# Agent 테스트 결과

> **한눈에**
> - 자동 테스트 42개 통과 (가짜 Gemini + 진짜 MCP 서버 객체, 네트워크 없음)
> - 실제 Gemini 2차 실행: **8문항 모두 `ok`**, 유형 분류 8/8, 1.3~7.3초
> - 1차 실행에서 문제 6개 발견 → 고친 뒤 2차 통과 (아래 표)

`pytest -q tests/test_agent.py` → **42개 통과** (2026-12-16, 오프라인: Gemini는 `FakeAgentLLM`, MCP는 진짜 서버 객체에 네트워크 없이 연결, 시세는 가짜)

| 묶음 | 확인한 것 |
| --- | --- |
| 정상 흐름 | 시세(`get_price`), 병렬 호출 = 1라운드, `ask_board` 출처에 작성일, 상세 화면 `post_id` 전달, 범위 밖은 Gemini 1번 |
| 안전장치 | 같은 호출 차단(`repeated_call`), 6라운드 한도(`max_iterations`), 복구 가능 오류 1번 재시도(`recovered`), 두 번째 오류 중단, 치명적 오류 즉시 중단 + 실패 이유, RAG 한도·Gemini 429 |
| 검증 | 지어낸 가격 → `verification_failed`, tool 없이 답 → 중단, 반올림·한국어 금액 단위 허용 |
| AI로 점검 | 허용 목록 밖 tool 거절, 전체 흐름(중복 → 상세 → 제목·태그), 후보가 있는데 `get_post`를 안 부르면 중단, 추천하지 않은 태그 버림 |
| 웹 | 입력 검사 7가지, 대화 기록 전달·5턴·TTL, 분당 제한, MCP 서버 꺼짐 → 503 |
| Gemini 변환 | 자동 호출 꺼짐, model 차례 원본 보존(생각 서명), function_response에 같은 id |

## 실제 Gemini 1차 실행 (2026-12-16 19:22, `python -m agent.try_agent`, gemini-3.5-flash-lite)

8문항 중 tool 선택은 모두 맞았고(뉴스→`ask_board`, 시세→`get_price`, 통계→`get_sentiment_stats`, 중복→`detect_duplicate`, 점검→4개 tool, 범위 밖→Gemini 1번), 걸린 시간은 1.4~6초(운영자 보조만 12.9초). 아래 문제를 찾아 고쳤습니다.

| 문제 | 원인 | 고친 곳 |
| --- | --- | --- |
| 최종 답변이 `{{...}}`로 와서 JSON을 못 읽고 원문이 화면에 그대로 나옴 (3문항) | 지시문 JSON 예시를 `{{ }}`로 적었는데 그 부분은 format을 거치지 않아 Gemini가 그대로 따라 씀 | `prompts.py` 예시를 `{ }`로, `verify.parse_final`이 겹친 중괄호도 읽게 |
| 시세 답이 검증에서 막힘 ("근거 없는 숫자 0.3, 0.21") | tool은 등락률을 `-0.3`으로, 답변은 "0.3% 하락"으로 씀 → 부호 차이 | `verify._close`가 절댓값으로 비교 |
| RAG 답의 근거 번호 `[1]`을 Agent가 글 ID `[#1]`로 착각 | `ask_board` 결과에 RAG 근거 번호가 그대로 있었음 | `service._ask_board`가 `[1]` → `[#글ID]`로 바꿔서 전달 |
| 댓글 요약·운영자 보조 질문에 글 ID가 안 감 → 검색만 5라운드 | 수집 뉴스에 댓글이 하나도 없어 스크립트가 글을 못 고름 | `try_agent.py`는 댓글 글이 없으면 최신 글로. 데모 댓글은 `python -m db.demo_comments` (J 승인, 작성자 demo_*) |
| 중복 후보 글에 작성일이 없음 | `detect_duplicate` 결과에 날짜가 없음 | `service.run`이 DB에서 채움 |
| 검증에서 막힌 답을 볼 수 없음 | 로그에 고정 문장만 남음 | 실행 로그에 `rejected_answer` 추가 |

결과 원본: `real_run_1.json` (1차).

## 2차 실행 (2026-12-16 19:30, 고친 뒤 + 데모 댓글)

**8문항 모두 `ok`**, 유형 분류 8/8 정확, 7문항이 1라운드(AI로 점검만 2라운드), 1.3~7.3초. 원본: `real_run.json`. 결과 표는 [README 10~11절](../../../README.md#11-테스트-질문-5개와-결과).
