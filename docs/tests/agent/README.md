# Agent 테스트 결과

`pytest -q tests/test_agent.py` → **34개 통과** (2026-12-16, 오프라인: Gemini는 `FakeAgentLLM`, MCP는 진짜 서버 객체에 네트워크 없이 연결, 시세는 가짜)

| 묶음 | 확인한 것 |
| --- | --- |
| 정상 흐름 | 시세(`get_price`), 병렬 호출 = 1라운드, `ask_board` 출처에 작성일, 상세 화면 `post_id` 전달, 범위 밖은 Gemini 1번 |
| 안전장치 | 같은 호출 차단(`repeated_call`), 6라운드 한도(`max_iterations`), 복구 가능 오류 1번 재시도(`recovered`), 두 번째 오류 중단, 치명적 오류 즉시 중단 + 실패 이유, RAG 한도·Gemini 429 |
| 검증 | 지어낸 가격 → `verification_failed`, tool 없이 답 → 중단, 반올림·한국어 금액 단위 허용 |
| AI로 점검 | 허용 목록 밖 tool 거절, 전체 흐름(중복 → 상세 → 제목·태그), 후보가 있는데 `get_post`를 안 부르면 중단, 추천하지 않은 태그 버림 |
| 웹 | 입력 검사 7가지, 대화 기록 전달·5턴·TTL, 분당 제한, MCP 서버 꺼짐 → 503 |
| Gemini 변환 | 자동 호출 꺼짐, model 차례 원본 보존(생각 서명), function_response에 같은 id |

**아직 안 한 것**: 실제 Gemini 키로 요청 유형별 질문 확인 (J의 Docker에서).
