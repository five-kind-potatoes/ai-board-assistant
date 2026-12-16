# coin-feed-assistant

코인 뉴스 자동 수집, 번역·요약 피드와 RAG·MCP·Agent 챗봇

> 과제 "AI 응용한 게시판 도우미" 개인 프로젝트입니다. 과제 원문은 [docs/assignment.md](docs/assignment.md)에 있습니다.
> 현재 상태: **Day 1 완료** (게시판 목록·상세·작성·댓글이 SQLite로 동작, AI 기능은 아직). 진행 상황은 [docs/roadmap.md](docs/roadmap.md).

> 이 서비스의 요약, 번역, 호재/악재 분류는 참고용이며 투자 조언이 아닙니다.

## 1. 프로젝트 소개

해외 코인 뉴스를 30분마다 모아 한국어로 번역·요약하고 호재/악재를 표시하는 뉴스 피드 게시판입니다.
오른쪽 아래 AI 도우미에게 뉴스 내용(RAG)이나 시세·통계(MCP tool)를 물어볼 수 있고,
분석글을 쓸 때 "AI로 점검"으로 중복 여부와 인용한 시세를 확인받을 수 있습니다.
자세한 의도는 [docs/overview.md](docs/overview.md).

## 2. 사용 기술

Flask, SQLite, Chroma, Gemini API(google-genai) (Claude로 교체 가능), HTML/CSS/JavaScript

## 3. 실행 방법과 환경 변수

Docker Desktop 이미지 안에서 개발하고 실행합니다. 패키지는 [requirements.txt](requirements.txt)에 모여 있고 빌드할 때 한 번에 설치됩니다.
처음 세팅한다면 **[docs/setup-guide.md](docs/setup-guide.md)** 를 순서대로 따라 하세요 (설치, clone, .env, 실행, 문제 해결, git 습관).

```powershell
# Windows PowerShell
Copy-Item .env.example .env        # API 키 채우기 (커밋 금지, 이미지에도 안 들어감)
docker compose up --build          # http://localhost:5000
docker compose exec web pytest     # 테스트 (다른 터미널에서)
```

환경 변수는 [.env.example](.env.example) 참고. SQLite와 Chroma 데이터는 Docker 볼륨(`db-data`, `chroma-data`)에 저장됩니다.

<details>
<summary>Docker 없이 실행하기</summary>

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```
</details>

## 4. 웹 화면 설명

| 화면 | 상태 |
| --- | --- |
| 홈 피드 = 게시글 목록 (`/`): 꼭 봐야 할 소식, 인기 소식, 키워드 이슈, 호재/악재 게이지, 필터, 날짜별 속보(제목, 작성자, 태그, 작성일), 마켓 | 동작 (키워드 이슈와 마켓 시세는 더미) |
| 게시글 상세 (`/posts/<id>`): 본문, 호재/악재 반응, AI 요약·분석 버튼, 댓글 목록/정렬/작성 | 동작 (AI 버튼은 스텁) |
| 게시글 작성 (`/posts/new`): 제목, 본문, 작성자, 의견, 태그, 코인 + "AI로 점검" | 저장 동작 (AI로 점검은 스텁) |
| AI 도우미 팝업 (모든 화면) | UI만 (응답은 스텁) |

## 5. API 목록

| Method | Path | 역할 | 상태 |
| --- | --- | --- | --- |
| GET | /api/posts | 게시글 목록 (`?coin=`, `?tag=`, `?limit=`) | 동작 |
| GET | /api/posts/<id> | 게시글 상세 + 댓글 | 동작 |
| POST | /api/posts | 게시글 작성 | 동작 |
| POST | /api/posts/<id>/comments | 댓글 작성 | 동작 |
| POST | /api/posts/<id>/reactions | 호재/악재 반응 (추가) | 동작 |
| POST | /api/rag/ask | 뉴스 기반 질의응답 | 동작 |
| POST | /api/agent/run | Agent 실행 (챗봇, "AI로 점검") | 동작 |

## 6. 데이터 구조

SQLite + SQLAlchemy. 테이블은 `posts`, `comments`, `tags`, `post_tags`, `post_coins`이고, 자세한 컬럼은 [db/README.md](db/README.md).
게시글은 수집기가 RSS에서 가져온 실제 코인 뉴스입니다 (`python -m collector.run`, [collector/README.md](collector/README.md)). 처음 실행하면 DB가 비어 있으니 수집기를 한 번 돌리세요.

API 응답 예 (`GET /api/posts/3`, 일부):

```json
{
  "id": 3,
  "title": "대형 거래소 해킹 의혹, 일부 코인 출금 일시 중단",
  "summary": "한 해외 거래소가 이상 출금을 감지해 ...",
  "author": "collector",
  "tags": ["거래소", "보안"],
  "coins": ["BTC", "ETH", "XRP"],
  "sentiment": "bearish",
  "reactions": {"bullish": 12, "bearish": 340},
  "source_url": "https://<언론사 도메인>/<기사 경로>",
  "comments": [{"id": 1, "author": "student05", "body": "공지 원문도 같이 보면 좋겠네요.", "created_at": "2026-12-11T13:20:00"}],
  "created_at": "2026-12-11T13:05:00"
}
```

오류 응답은 `{"error": "invalid_input" | "not_found" | "not_implemented", "message": "한국어 설명"}` 형식입니다.

## 7. RAG 구현 방식

TODO ([rag/](rag/))

## 8. MCP tool 목록

공식 MCP Python SDK(v2, `MCPServer`)로 만든 서버가 docker compose의 `mcp` 서비스(`http://mcp:8000/mcp`, Streamable HTTP)로 뜹니다. 모두 읽기 전용입니다.

| Tool | 역할 |
| --- | --- |
| `search_posts` | 키워드, 코인, 태그, 감성, 기간으로 글 목록 |
| `get_post` | ID로 본문, 감성 이유, 댓글 |
| `get_sentiment_stats` | 기간별 호재/악재/중립 비율, 많이 나온 코인·태그 |
| `get_price` | 업비트 원화 현재가, 등락률 |
| `detect_duplicate` | 초안과 비슷한 글 + 중복 가능성 (RAG 검색 재사용) |
| `suggest_tags` | 기존 태그와 코인 추천 |

입력 검증(스키마 + 업무 규칙), 오류 응답(`{"error", "message"}`), 호출 로그(`logs/mcp_tools.jsonl`)는 [docs/mcp/README.md](docs/mcp/README.md), 파일 구성과 실행 방법은 [mcp_server/](mcp_server/README.md)를 보세요.

## 9. Agent 처리 흐름

```text
질문 → [Gemini] tool 고르기 → [runner] 검사(허용 목록·반복·범위 밖) → MCP/로컬 tool 실행 → 결과를 Gemini에 → … (최대 6라운드)
     → 최종 답변 → [verify] 근거 없는 숫자·빠진 필수 tool 검사 → 답변 + 참고 글 + 사용한 tool + 실행 로그(logs/agent_runs.jsonl)
```

판단은 Gemini의 tool calling(수동 모드), 실행·안전장치·기록은 우리 코드([agent/runner.py](agent/runner.py))입니다.
결정 사항과 요청 유형별 tool은 [docs/agent/README.md](docs/agent/README.md), 파일 구성은 [agent/](agent/README.md)를 보세요.

## 10. 통합 시나리오 실행 결과

TODO ("AI로 점검")

## 11. 테스트 질문 5개와 결과

TODO

## 12. 구현하며 배운 점

TODO

## 13. 한계점과 개선 아이디어

TODO

## 폴더 구조

```text
app/          Flask 웹 앱 (화면, API, 템플릿, 정적 파일)
collector/    RSS 뉴스 수집 → DB 저장 → Chroma 색인 (이후: 30분 주기, 번역·요약·감성 분류)
db/           SQLite 스키마와 접근 코드
data/         RAG 평가 질문 (rag_eval.json)
rag/          게시글 → chunk → embedding → 검색 → 출처 있는 답변
mcp_server/   게시판 기능을 MCP tool로 노출
agent/        요청 분류, tool 선택, 반복 제어, 실행 로그
tests/        pytest
docs/         과제 원문, 개요, 아키텍처, 로드맵
logs/         tool·Agent 실행 로그 (커밋 안 함)
Dockerfile, docker-compose.yml   개발용 Docker 이미지와 실행 설정
```

각 폴더의 README.md에 역할과 과제 항목 매핑이 있습니다.
