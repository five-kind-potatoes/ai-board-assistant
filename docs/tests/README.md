# 테스트·측정 결과 요약

> **한눈에**
> - 자동 테스트 **302개 통과** (2026-12-16, `pytest -q`, 외부 API 호출 없음)
> - 실제 Gemini·업비트·RSS 측정은 기술별 폴더에 (무료 키로 측정, 다시 돌리면 조금 다를 수 있음)

## 자동 테스트

```powershell
docker compose exec web pytest -q                       # 전체
docker compose exec web pytest -q tests/test_agent.py   # 파일 하나만
```

| 영역 | 파일 | 테스트 수 | 결과 문서 |
| --- | --- | --- | --- |
| 게시판 API·화면 | `test_api.py`, `test_pages.py`, `test_feed.py` | 17 + 7 + 15 = 39 | - |
| RAG | `test_rag_*.py` 6개 | 144 | [rag/](rag/README.md) |
| 수집기 | `test_collector.py` | 14 | [collector/](collector/README.md) |
| 감성 분류 + 번역 | `test_sentiment.py` | 26 | [sentiment/](sentiment/README.md) |
| 시세 탭 | `test_market.py` | 12 | [market/](market/README.md) |
| MCP tool | `test_mcp_tools.py` | 25 | [mcp/](mcp/README.md) |
| Agent | `test_agent.py` | 42 | [agent/](agent/README.md) |
| **합계** | | **302** | |

## 실제 API 측정 (요약)

| 영역 | 결과 | 상세 |
| --- | --- | --- |
| RAG | 임계값 0.68 측정, 32문항 평가에서 잘못된 거절·출처 0 | [rag/](rag/README.md) |
| 감성 분류 | 30건 정확도 90%, 정반대 오답 0 | [sentiment/](sentiment/README.md) |
| MCP | J PC Docker에서 tool 6개 모두 동작 | [mcp/](mcp/README.md) |
| Agent | 8문항 모두 정상, 유형 분류 8/8 | [agent/](agent/README.md) |
| 수집기 | 첫 수동 수집 72건, 30분 자동 수집 동작 | [collector/](collector/README.md) |
