# MCP tool 테스트 결과

> **한눈에**
> - 자동 테스트 25개 통과 (진짜 MCP 프로토콜, in-process 연결)
> - J PC Docker에서 tool 6개 모두 실제 데이터로 동작 (2026-12-15)
> - 관찰: 수집 글 태그가 영문 RSS 분류라 `suggest_tags` 후보가 적음 → backlog

자동 테스트 **25개** 통과 (`tests/test_mcp_tools.py`). 모두 진짜 MCP 프로토콜(`mcp.Client`에 서버 객체를 넘기는 in-process 연결)로 호출합니다.
업비트는 가짜 캐시, 임베딩은 `FakeEmbedder` + 임시 Chroma라 외부 API를 부르지 않습니다.

| 확인 항목 | 테스트 |
| --- | --- |
| tool 6개 목록, 설명, 읽기 전용 힌트, 스키마 제약 노출 | 1 |
| `search_posts`: 키워드, 코인 별칭+감성, 기간+태그, 잘못된 입력 5종 | 8 |
| `get_post`: 댓글 개수 제한, 없는 ID, 잘못된 ID, 인자 누락 | 2 |
| `get_sentiment_stats`: 분류 대기 글은 비율에서 제외, 빈 기간 | 2 |
| `get_price`: 별칭·중복 정리, 지원 안 하는 코인, 업비트 장애 | 3 |
| `detect_duplicate`: 같은 글 high, 무관한 글 low, 입력 규칙, Gemini 429·자체 한도 | 4 |
| `suggest_tags`: 기존 태그+코인 추천, 맞는 태그 없음 | 2 |
| 로그: 성공·스키마 실패·없는 tool 모두 기록, 긴 인자 자름 / 크래시 내용 숨김 | 2 |
| 오류 코드 목록 밖의 코드 금지 | 1 |

## 실제 환경 확인 (J님 PC Docker, 2026-12-15 17:08 KST)

`docker compose up -d --build` → `mcp` 컨테이너 기동 → `docker compose exec web python -m mcp_server.try_tools --url http://mcp:8000/mcp` (Streamable HTTP).

| tool | 결과 |
| --- | --- |
| Docker 안 pytest | 25개 통과 |
| `search_posts` "ETF" | 3건 (실제 수집 글) / 날짜 순서 오류 → `invalid_input` |
| `get_post` | 정상 / 없는 ID → `not_found` |
| `get_sentiment_stats` (최근 7일) | 138건, 분류 138건: 호재 13.0%, 악재 28.3%, 중립 58.7%, 상위 코인 BTC 63건 |
| `get_price` 비트코인, ETH | 실제 업비트 원화 시세 (stale=false) / PEPE → `invalid_input` |
| `suggest_tags` | ETH + `ETF` 태그 |
| `detect_duplicate` (실제 Gemini 임베딩) | medium, 최고 유사도 0.79 (ETF 자금 유입 기사), 1.4초 |
| 로그 | 호출마다 `logs/mcp_tools.jsonl`에 1줄, 오류 코드 포함 |

관찰: 실제 수집 글 태그는 RSS 분류(Featured, News, Markets 등 영문)라 `suggest_tags`가 고를 한국어 태그가 적습니다. 수집 태그 정리는 [backlog](../../backlog.md)에 둡니다.
