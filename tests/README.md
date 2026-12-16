# tests/

> **한눈에**: pytest 302개, 외부 API(Gemini·업비트·RSS) 호출 없이 돌아감. 실행: `docker compose exec web pytest -q`. 파일별 수와 측정 결과는 [docs/tests/](../docs/tests/README.md).

| 파일 | 확인하는 것 |
| --- | --- |
| `conftest.py` | `app` fixture (테스트마다 새 DB + 고정 글 33개), 빈 DB가 필요하면 `empty_app` |
| `fixtures/posts.json`, `fixtures/load.py` | 테스트 전용 고정 게시글 33개 (실제 앱은 안 씀) |
| `fixtures/rss_sample.xml` | 수집기 테스트용 가짜 RSS |
| `test_api.py`, `test_pages.py`, `test_feed.py` | 게시판 API, 화면, 홈 피드 더보기·새 소식 |
| `test_rag_*.py` (6개) | RAG 단계별: 문서 변환, 청킹, 임베딩, 색인, 검색, 답변 |
| `test_collector.py` | 수집: 정규화, 중복 제거, 피드 실패 격리, 증분 색인, 스케줄러 |
| `test_sentiment.py` | 번역 + 호재/악재 분류, 인젝션 방어, 실패 처리 |
| `test_market.py` | 업비트 시세 조회·캐시·장애 |
| `test_mcp_tools.py` | MCP tool 6개: 검증, 오류 형식, 호출 로그 |
| `test_agent.py` | Agent 루프, 안전장치, 답변 검증, "AI로 점검", 웹 API |
