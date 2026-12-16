# 테스트·측정 결과 요약

기술별로 폴더를 나눠, 수치와 핵심 결과만 적었습니다. 전체 자동 테스트: **278개 통과** (오프라인, 외부 API 호출 없음, `pytest -q`).

| 폴더 | 내용 |
| --- | --- |
| [rag/](rag/README.md) | 단계별 테스트 수, 임계값 측정, 32문항 종단 평가, 프롬프트 인젝션 확인 |
| [collector/](collector/README.md) | RSS 수집기 테스트와 실측 |
| [market/](market/README.md) | 시세 탭 테스트 |
| [sentiment/](sentiment/README.md) | 호재/악재 분류 + 번역 테스트, 정확도 실측 |
| [mcp/](mcp/README.md) | MCP tool 6개: 검증, 오류 형식, 호출 로그 |
| [agent/](agent/README.md) | Agent 루프·안전장치·검증·"AI로 점검" (가짜 LLM) |

기준일 2026-12-12. 실제 Gemini 호출 수치는 무료 키로 한 측정이라 다시 돌리면 조금 달라질 수 있습니다.
