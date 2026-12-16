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
| 홈 뉴스룸 = 게시글 목록 (`/`): 호재/중립/악재 비율, 주요 소식 카드 3개, 탭(전체·호재·악재·사용자 글), 최신/많이 본 뉴스, 코인 선택, 목록 20개(제목, 요약, 작성자, 태그, 작성일) + 더보기, 새 소식 N개 알림 | 동작 |
| 게시글 상세 (`/posts/<id>`): 본문, 호재/악재 반응, "요약 보기"(AI 도우미로 이 글 요약 질문), 댓글 목록/정렬/작성 | 동작 |
| 게시글 작성 (`/posts/new`): 제목, 본문, 작성자, 의견, 태그, 코인 + "AI로 점검" | 동작 |
| AI 도우미 팝업 (모든 화면): 답변, 참고 글, 사용한 tool | 동작 |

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

글쓰기 화면에 초안을 넣고 "AI로 점검"을 누른 결과입니다 (2026-12-16 19:31, 실제 Gemini `gemini-3.5-flash-lite` + MCP, `python -m agent.try_agent`의 6번 문항. 이 문항만 다시 돌리려면 `--only 6`).

입력 초안
```text
제목: ETF 유입 계속되면 BTC 버틸까?
본문: ETF 유입이 계속돼서 BTC가 1억 4천만 원 위에서 버틸 것 같습니다. 올려도 될까요?
```

Agent가 한 일 (2라운드, 3.8초)
1. `detect_duplicate` + `suggest_tags` + `get_price`를 한 라운드에 동시 호출 (초안에 원화 가격이 있어서 시세도 확인)
2. 가장 비슷한 글을 `get_post`로 상세 확인 → 최종 답변

| 항목 | 결과 |
| --- | --- |
| 중복 가능성 | 보통(medium). 가장 비슷한 글 #10 유사도 0.761 |
| 관련 게시글 | #10 Bitcoin ETF Buyers Return With $632M in Two Days (0.761), #99 비트코인 ETF 6주 연속 유출 마감 (0.743), #72, #159, #61 |
| 제안 | 새 글로 올리기: "기존 글과 주제는 비슷하나 새로운 가격 전망과 관점을 다루고 있어 새 글로 등록하기 적합합니다." |
| 개선된 제목 | ETF 유입 지속 시 비트코인(BTC) 가격 방어 가능할까? |
| 추천 태그 | ETF, BTC |
| 시세 확인 | 초안에 적힌 1억 4천만 원은 현재 비트코인 시세와 차이가 있습니다. |
| 사용한 tool | detect_duplicate, suggest_tags, get_price, get_post |

중복 수준·관련 글·태그 후보는 tool 결과에서 코드가 그대로 가져오고, Gemini는 제목과 제안 이유만 씁니다 ([agent/runner.py](agent/runner.py) `_build_check`).
화면에서는 "제목에 적용", "태그에 적용" 버튼으로 제안을 바로 반영한 뒤 저장합니다.

## 11. 테스트 질문 5개와 결과

실제 Gemini + MCP로 실행 (2026-12-16 19:30, `docker compose exec web python -m agent.try_agent`). 원본: [docs/tests/agent/real_run.json](docs/tests/agent/real_run.json)

| # | 질문 | 분류된 유형 | 사용한 tool | 라운드 / 시간 | 결과 요약 |
| --- | --- | --- | --- | --- | --- |
| 1 | ETF 자금 유입 관련 뉴스 알려줘 | 게시판 질문 답변 | ask_board (RAG) | 1 / 4.1초 | 12-09 기사(#10) "이틀간 약 6억 3,200만 달러 유입", 12-14 기사(#99) "지난주 5억 7,100만 달러 유입으로 6주 유출 마감". 글마다 작성일 표시 |
| 2 | BTC랑 ETH 지금 얼마야? | 시세 질문 | get_price | 1 / 7.3초 | 업비트 기준 BTC 59,953,000원(-0.47%), ETH 1,873,000원(-0.27%) |
| 3 | 이번 주 호재/악재 비율이랑 많이 나온 코인 알려줘 | 주간 리포트 | get_sentiment_stats | 1 / 2.7초 | 12-10~12-16 분류된 글 171건: 호재 12.9%, 악재 30.4%, 중립 56.7%. 많이 나온 코인 BTC 73, ETH 12, XRP 4 |
| 4 | (181번 글 화면에서) 이 글 댓글 흐름 정리해줘 | 댓글 요약 | get_post | 1 / 3.0초 | "바닥 확인 후 보유" vs "추세 전환으로 보기 이르다"의 대립 → 단기 매도 주의, 분할 매수 제안 → 운영 계정의 자제 요청 → 초보 질문 순서로 요약 |
| 5 | 비트코인 현물 ETF에 자금이 계속 들어온다는 내용으로 새 글을 쓰려는데 비슷한 글이 이미 있어? | 중복 글 확인 | detect_duplicate | 1 / 4.1초 | 중복 수준 보통(medium), 비슷한 글 #10, #99. 다른 근거나 관점을 더하면 새 글로 올려도 된다고 제안 |

추가로 확인한 요청 (같은 실행)
- 운영자 보조 "이 글 댓글 중에 과열되거나 논쟁이 심한 게 있어?" → `get_post` 1번. demo_hodler와 demo_bear 사이의 감정적 언쟁을 짚고, 중재 댓글과 자제 요청도 함께 보고
- 범위 밖 "오늘 점심 뭐 먹을까?" → `reply_out_of_scope`, Gemini 1번 호출로 고정 안내 문장
- 4번과 운영자 보조의 댓글은 시연용 데모 댓글입니다 (`python -m db.demo_comments`, 작성자 `demo_*`). 수집한 실제 뉴스에는 댓글이 없습니다.

1차 실행에서 찾은 문제(지시문의 `{{ }}`, 등락률 부호 때문에 막힌 숫자 검증, RAG 근거 번호 혼동 등)와 고친 내용은 [docs/tests/agent/README.md](docs/tests/agent/README.md)에 있습니다.

## 12. 구현하며 배운 점

> 초안입니다. J가 자기 말로 고쳐 쓸 예정입니다.

- **RAG는 "검색 + 근거 검증"이 핵심**: 임계값(0.68)은 감으로 정하면 쓸모가 없고, 답할 수 있는 질문과 없는 질문을 실제로 재서 정해야 했습니다. LLM이 준 인용 번호도 코드가 다시 확인해야 합니다.
- **MCP tool = 설명과 스키마가 붙은 함수**: LLM은 docstring과 타입 제약을 보고 tool을 고릅니다. 그래서 "언제 쓰지 말지"까지 적는 것이 선택 정확도에 영향을 줍니다. 오류를 프로토콜 오류가 아니라 결과(`{error, message}`)로 돌려줘야 LLM이 이유를 읽고 대처할 수 있습니다.
- **Agent의 판단은 LLM, 안전은 코드**: tool 선택은 Gemini에 맡기되 최대 반복, 같은 호출 차단, 허용 목록, 숫자 검증은 모두 우리 루프에서 합니다. 수동 function calling을 고른 이유입니다.
- **가짜 LLM 테스트와 실제 실행은 다르다**: 가짜 LLM으로 278개 테스트가 통과했지만, 실제 Gemini 1차 실행에서 지시문의 `{{ }}`를 그대로 따라 쓰는 문제, "0.3% 하락"처럼 부호를 말로 바꾸는 문제를 처음 발견했습니다. 실행 로그(`logs/agent_runs.jsonl`)가 원인 찾기에 결정적이었습니다.
- **무료 한도는 설계 조건**: 질문당 Gemini 호출 수를 세면서 설계했습니다 (분류 호출 없애기, 범위 밖은 1번에 끝내기, 치명적 오류는 재시도 없이 중단).

## 13. 한계점과 개선 아이디어

- **숫자 검증의 한계**: "근거에 있던 숫자인가"만 봅니다. 숫자를 다른 코인에 잘못 붙이는 실수는 못 잡고, 10 이하 정수는 검사하지 않습니다.
- **반복 차단의 한계**: 같은 tool + 완전히 같은 인자만 막습니다. 인자를 조금씩 바꾸는 반복은 최대 6라운드에서야 멈춥니다.
- **중복 판정 기준**: 0.85/0.75는 임시값입니다. 실제 뉴스로 "같은 사건 다른 기사" 쌍을 모아 다시 재야 합니다 (실제 점검에서 같은 ETF 유입 기사들이 0.74~0.76).
- **시세 범위**: 업비트 원화 코인만 됩니다. 금·은·주식 시세나 과거 가격은 답하지 못합니다 (get_price 확장 또는 외부 검색 tool이 필요).
- **대화 기록**: 서버 메모리에만 있어서 재시작하면 사라지고, 서버가 여러 개면 공유되지 않습니다.
- **댓글 데이터**: 수집 뉴스에는 댓글이 없어 댓글 요약·운영자 보조는 데모 댓글로 시연했습니다.
- **개선 아이디어**: 중복 기준 재측정, 같은 사건 기사 묶기(detect_duplicate 재사용), MCP 연결 재사용으로 응답 시간 단축, 실패한 질문을 실행 로그에서 자동으로 테스트 케이스로 만들기.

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
