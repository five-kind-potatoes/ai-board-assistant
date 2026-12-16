# data/

> **한눈에**: 평가용 데이터만 있음. 게시글은 여기 없고 수집기(`collector/`)가 DB에 넣음.

| 파일 | 쓰는 곳 | 내용 |
| --- | --- | --- |
| `rag_eval.json` | `python -m rag.tune`, `python -m rag.evaluate` | RAG 평가 질문 (근거 있음·없음·함정) |
| `sentiment_eval.json` | `python -m sentiment.evaluate` | 실제 기사 30건 + 사람이 붙인 호재/악재/중립 정답 |

- ⚠️ `rag_eval.json`은 예전 더미 게시글 기준 → 실제 뉴스로 다시 만들고 임계값(`RAG_MIN_SIMILARITY`) 재측정 필요 ([backlog](../docs/backlog.md))
