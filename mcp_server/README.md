# mcp_server/ : MCP tool

> **한눈에**: 게시판 기능을 Agent가 부를 수 있는 읽기 전용 tool 6개로 제공. **과제 8. MCP 구현**. `mcp` 컨테이너, `http://mcp:8000/mcp`. 설계 이유: [docs/mcp/](../docs/mcp/README.md)

| Tool | 역할 | 읽는 곳 | Gemini |
| --- | --- | --- | --- |
| `search_posts` | 키워드, 코인, 태그, 감성, 기간으로 글 목록 (최신순) | SQLite | 없음 |
| `get_post` | ID로 본문, 감성 이유, 댓글 | SQLite | 없음 |
| `get_sentiment_stats` | 기간별 호재/악재/중립 개수·비율, 많이 나온 코인·태그 | SQLite | 없음 |
| `get_price` | 업비트 원화 현재가, 등락률 | 업비트 공개 API | 없음 |
| `detect_duplicate` | 초안과 의미가 비슷한 글 + 중복 가능성 high/medium/low | Chroma (RAG 4단계 검색) | 임베딩 1회 |
| `suggest_tags` | 기존 태그 중 어울리는 것 + 글에 나온 코인 | SQLite | 없음 |

모두 **읽기 전용**입니다. 글·댓글 저장은 tool로 열지 않았습니다 (통합 시나리오에서도 저장은 사용자가 직접).

## 파일

| 파일 | 내용 |
| --- | --- |
| `server.py` | 진입점. `build_server()`로 서버를 만들고 tool 등록. `LoggedMCPServer.call_tool`이 모든 호출의 로그와 오류 변환을 맡음 |
| `tools/posts.py` | `search_posts`, `get_post`, `get_sentiment_stats` |
| `tools/market.py` | `get_price` |
| `tools/writing.py` | `detect_duplicate`, `suggest_tags`, Gemini 호출 한도(`CallLimiter`) |
| `schema.py` | 여러 tool이 같이 쓰는 입력 타입 (날짜, 코인) |
| `validation.py` | 스키마로 표현하기 어려운 업무 규칙 검사 |
| `errors.py` | `ToolFailure(code, message)`, 오류 코드 목록 |
| `tool_log.py` | 호출 로그 `logs/mcp_tools.jsonl` |
| `try_tools.py` | tool을 하나씩 불러 요청/응답을 출력하는 스크립트 |

## 실행 (VS Code 터미널)

```powershell
docker compose up -d --build            # web, collector와 함께 mcp 서비스(포트 8000)가 뜹니다
docker compose logs -f mcp              # 서버 로그
docker compose exec web python -m mcp_server.try_tools --skip-gemini              # 서버를 프로세스 안에서 만들어 호출
docker compose exec web python -m mcp_server.try_tools --url http://mcp:8000/mcp  # 떠 있는 mcp 서비스에 HTTP로 호출
docker compose exec web python -m mcp_server.try_tools --tool get_post --args '{\"post_id\": 1}'
Get-Content logs\mcp_tools.jsonl -Tail 5 -Encoding UTF8                        # 호출 로그
```

## 환경 변수 (선택)

| 이름 | 기본값 | 뜻 |
| --- | --- | --- |
| `MCP_TOOL_LOG` | `logs/mcp_tools.jsonl` | 호출 로그 위치 |
| `MCP_DUP_HIGH` / `MCP_DUP_MEDIUM` | `0.85` / `0.75` | 중복 판정 기준 (임시값) |
| `MCP_DUP_RATE_PER_MIN` | `10` | `detect_duplicate` 분당 호출 한도 (Gemini 무료 한도 보호) |
| `MCP_FAKE_EMBEDDINGS` | (없음) | `1`이면 가짜 임베딩 (연습용, `rag.index --fake`로 만든 색인과 짝) |
