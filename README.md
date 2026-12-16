# CoinBrief

해외 코인 뉴스를 30분마다 모아 한국어로 번역하고 호재/악재를 표시하는 뉴스 게시판 + RAG·MCP·Agent AI 도우미

> **한눈에**
> - 과제 "AI 응용한 게시판 도우미" 개인 프로젝트 (과제 원문: [docs/assignment.md](docs/assignment.md))
> - 게시판(목록·상세·작성·댓글) + RAG 질의응답 + MCP tool 6개 + Agent + 통합 시나리오 "AI로 점검" 모두 동작
> - 실행: `docker compose up --build` → http://localhost:5000
> - 자동 테스트 302개 통과 (외부 API 호출 없음)
>
> 요약, 번역, 호재/악재 분류는 참고용이며 투자 조언이 아닙니다.

## 목차

1. [프로젝트 소개](#1-프로젝트-소개) · 2. [사용 기술](#2-사용-기술) · 3. [실행 방법과 환경 변수](#3-실행-방법과-환경-변수) · 4. [웹 화면](#4-웹-화면)
5. [API 목록](#5-api-목록) · 6. [데이터 구조](#6-데이터-구조) · 7. [RAG 구현 방식](#7-rag-구현-방식) · 8. [MCP tool 목록](#8-mcp-tool-목록)
9. [Agent 처리 흐름](#9-agent-처리-흐름) · 10. [통합 시나리오 실행 결과](#10-통합-시나리오-실행-결과) · 11. [테스트 질문 5개와 결과](#11-테스트-질문-5개와-결과)
12. [구현하며 배운 점](#12-구현하며-배운-점) · 13. [한계점과 개선 아이디어](#13-한계점과-개선-아이디어) · [폴더 구조](#폴더-구조) · [문서 지도](#문서-지도)

## 1. 프로젝트 소개

- **무엇**: 코인 뉴스 피드 게시판
  - RSS 3곳(CoinDesk, Decrypt, CryptoSlate)에서 30분마다 수집
  - Gemini가 한 번 호출로 한국어 번역 + 호재/악재/중립 분류
  - 원문 전문은 저장하지 않음 (제목, 300자 발췌, 원문 링크만)
- **AI 도우미** (오른쪽 아래 팝업)
  - 뉴스 내용 질문 → RAG (근거 글 번호·제목 표시)
  - 시세·통계 질문 → MCP tool
  - 무엇을 쓸지는 Agent(Gemini tool calling)가 고르고, 안전장치·기록은 우리 코드
- **AI로 점검** (글쓰기 화면): 초안의 중복 가능성, 관련 글, 개선 제목, 추천 태그, 적힌 시세 확인
- 왜 이 주제인가: 게시글이 매일 쌓이고, 의미 검색(RAG)과 정확한 값 조회(tool)가 둘 다 필요해서 과제 목적에 맞음 → [docs/overview.md](docs/overview.md)

## 2. 사용 기술

| 영역 | 기술 | 비고 |
| --- | --- | --- |
| 웹 | Flask, Jinja 템플릿, HTML/CSS/JavaScript | 테마 토큰은 Astryx neutral CSS만 사용 |
| DB | SQLite + SQLAlchemy | `DATABASE_URL`로 PostgreSQL 이전 가능 |
| 벡터 저장소 | Chroma (cosine) | |
| LLM | Gemini `gemini-3.5-flash-lite` (google-genai 직접 호출) | 답변, 번역, 감성 분류, Agent |
| 임베딩 | Gemini `gemini-embedding-2`, 768차원 | |
| RAG | 직접 구현 (LangChain 없음) | 문서 변환 → chunk → 임베딩 → 검색 → 인용 답변 |
| MCP | 공식 Python SDK v2 (`MCPServer`, Streamable HTTP) | |
| Agent | Gemini 수동 function calling + 자체 루프 | 최대 6라운드, 반복 차단, 실행 로그 |
| 수집 | requests, feedparser, APScheduler | 30분 주기 |
| 시세 | 업비트 공개 API (키 불필요), TradingView 차트 위젯 | |
| 실행 환경 | Docker Desktop + docker compose | 서비스 3개: web, mcp, collector |

## 3. 실행 방법과 환경 변수

> 처음 세팅이면 **[docs/setup-guide.md](docs/setup-guide.md)** 를 순서대로 (설치, clone, .env, 실행, 문제 해결).
> 아래 명령은 모두 VS Code 터미널(PowerShell) 기준입니다.

### 실행 순서

```powershell
# 1) 환경 변수 파일 만들기 → GOOGLE_API_KEY 채우기 (.env는 커밋 금지, 이미지에도 안 들어감)
Copy-Item .env.example .env

# 2) 빌드하고 백그라운드로 실행 (web, mcp, collector 3개)
docker compose up -d --build

# 3) 처음 한 번: 뉴스 수집 + 번역·분류 + 색인 (이후는 collector 컨테이너가 30분마다 자동)
docker compose exec web python -m collector.run

# 4) 브라우저에서 http://localhost:5000
```

```powershell
# 테스트 (외부 API 호출 없음)
docker compose exec web pytest -q

# 상태와 로그
docker compose ps
docker compose logs -f collector
```

### compose 서비스

| 서비스 | 하는 일 | 주소 |
| --- | --- | --- |
| `web` | Flask 웹 + API + Agent | http://localhost:5000 |
| `mcp` | MCP 서버 (tool 6개) | 컨테이너끼리 `http://mcp:8000/mcp`, PC에서는 `http://localhost:8000/mcp` (127.0.0.1에만 열림) |
| `collector` | 30분마다 수집 → 번역·분류 → 색인 | 없음 (로그: `logs/collector.log`) |

- 데이터: SQLite는 `db-data`, Chroma는 `chroma-data` Docker 볼륨에 저장 (컨테이너를 지워도 남음)
- 소스 폴더가 컨테이너에 마운트됨 → 코드 수정이 바로 반영

### 환경 변수 ([.env.example](.env.example))

| 이름 | 필수 | 기본값 | 뜻 |
| --- | --- | --- | --- |
| `GOOGLE_API_KEY` | **필수** | | Gemini API 키 (무료 티어 가능) |
| `LLM_MODEL` | | `gemini-3.5-flash-lite` | 답변·번역·분류 모델 |
| `SENTIMENT_MODEL`, `AGENT_LLM_MODEL` | | `LLM_MODEL` | 분류용, Agent용 모델을 따로 쓸 때 |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM` | | `gemini-embedding-2`, `768` | 바꾸면 전체 재색인 필요 |
| `RAG_MIN_SIMILARITY`, `RAG_TOP_K` | | `0.68`, `5` | RAG 근거 기준, 근거 개수 |
| `RAG_RATE_LIMIT_PER_MIN`, `AGENT_RATE_LIMIT_PER_MIN` | | `10`, `6` | 무료 한도 보호 (서버 전체 분당) |
| `DATABASE_PATH`, `CHROMA_PATH` | | compose가 `/data/...`로 지정 | 저장 위치 |
| `COLLECT_MAX_AGE_HOURS` | | `168` | 이보다 오래된 기사는 수집 안 함 |

그 밖의 선택 항목(MCP 중복 기준, 로그 위치 등)은 `.env.example` 주석 참고.

<details>
<summary>Docker 없이 실행하기 (참고용, 검증은 Docker 기준)</summary>

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

- MCP 서버는 다른 터미널에서 `python -m mcp_server.server --port 8000`, `.env`에 `AGENT_MCP_URL=http://localhost:8000/mcp`
</details>

## 4. 웹 화면

| 과제 화면 | 경로 | 내용 |
| --- | --- | --- |
| 게시글 목록 | `/` (홈 뉴스룸) | 호재/중립/악재 비율, 주요 소식 3개, 탭(전체·호재·악재·사용자 글), 최신/많이 본 순, 코인 선택, 20개씩 + 더보기, "새 소식 N개" 알림 |
| 게시글 상세 | `/posts/<id>` | 번역 본문 + 원문 링크, 분류 이유, 호재/악재 반응, "요약 보기"(AI 도우미로 질문), 댓글 목록·정렬·작성 |
| 게시글 작성 | `/posts/new` | 제목, 본문, 작성자, 의견, 태그, 코인 + **"AI로 점검"** (제안을 버튼으로 바로 적용) |
| AI 도우미 | 모든 화면 오른쪽 아래 | 답변, 참고 글, 사용한 tool |
| (추가) 시세 | `/market` | 업비트 원화 시세표(5초 갱신) + TradingView 차트 |

- 모든 화면 하단에 "참고용, 투자 조언 아님" 문구 (`base.html` 상속)

## 5. API 목록

| Method | Path | 역할 |
| --- | --- | --- |
| GET | `/api/posts` | 게시글 목록 (`?coin=`, `?tag=`, `?limit=`) |
| GET | `/api/posts/<id>` | 게시글 상세 + 댓글 |
| POST | `/api/posts` | 게시글 작성 |
| POST | `/api/posts/<id>/comments` | 댓글 작성 |
| POST | `/api/posts/<id>/reactions` | 호재/악재 반응 (과제 외 추가) |
| POST | `/api/rag/ask` | 뉴스 기반 질의응답 (RAG) |
| POST | `/api/agent/run` | Agent 실행 (챗봇, "AI로 점검") |
| GET | `/api/market/tickers` | 시세 탭용 업비트 원화 시세 (3초 캐시) |

- 오류 응답 형식: `{"error": "invalid_input" | "not_found" | ..., "message": "한국어 설명"}`

## 6. 데이터 구조

- SQLite + SQLAlchemy, 컬럼 상세: [db/README.md](db/README.md)
- 게시글 = 수집기가 RSS에서 가져온 실제 뉴스 + 사용자 글 (처음 실행하면 DB가 비어 있음 → 3절의 수집 명령)

```mermaid
erDiagram
    posts ||--o{ comments : "댓글"
    posts ||--o{ post_tags : ""
    tags ||--o{ post_tags : ""
    posts ||--o{ post_coins : "관련 코인"
    posts {
        int id
        string title "번역 제목 (원문은 title_original)"
        string summary "번역 발췌 (원문은 summary_original)"
        string author "수집 글은 collector"
        string sentiment "bullish / bearish / neutral"
        string sentiment_status "pending / llm / user / failed"
        string sentiment_reason "AI 판단 이유"
        string source_url "원문 링크 (중복 제거 기준)"
        datetime created_at "KST"
    }
```

API 응답 형식 (`GET /api/posts/<id>`, 일부 필드, 값은 형식 예시):

```json
{
  "id": 10,
  "title": "(번역된 기사 제목)",
  "summary": "(번역된 300자 이내 발췌)",
  "author": "collector",
  "source": "Decrypt",
  "source_url": "https://<언론사 도메인>/<기사 경로>",
  "title_original": "(영문 원제목)",
  "tags": ["ETF"],
  "coins": ["BTC"],
  "sentiment": "bullish",
  "sentiment_status": "llm",
  "sentiment_reason": "(AI가 쓴 한 줄 판단 이유)",
  "reactions": {"bullish": 0, "bearish": 0},
  "comment_count": 0,
  "comments": [],
  "created_at": "2026-12-09T08:10:00"
}
```

## 7. RAG 구현 방식

> **한눈에**: LangChain 없이 5단계를 직접 구현. 근거가 기준(유사도 0.68) 미만이면 LLM을 부르지 않고 "근거 부족"으로 답하고, LLM이 붙인 인용 번호는 코드가 다시 검사합니다.

```mermaid
flowchart LR
    A[게시글 DB] -->|1 문서 변환| B[Document<br/>text + metadata]
    B -->|2 청킹 500자| C[Chunk]
    C -->|3 임베딩 768차원| D[(Chroma)]
    Q[질문] -->|임베딩| E[4 검색<br/>top-k + 필터 + 임계값]
    D --> E
    E -->|근거 있음| F[5 인용 프롬프트 → Gemini]
    E -->|근거 없음| G[근거 부족 답변<br/>LLM 호출 없음]
    F --> H[인용 번호 검증 → 답변 + 참고 글]
```

| 단계 | 파일 | 핵심 결정 |
| --- | --- | --- |
| 1 문서 변환 | `rag/documents.py`, `rag/aliases.py` | 제목·코인(별칭 포함: ETH = 이더리움 = Ethereum)·태그·출처·작성일을 텍스트 머리말로. 같은 정보를 metadata에도 (필터·인용용) |
| 2 청킹 | `rag/chunking.py` | 최대 500자, 문장 경계로 자름, 1문장 겹침, chunk마다 머리말 반복, 댓글은 본문과 따로 |
| 3 임베딩·색인 | `rag/embedding.py`, `rag/index.py` | `gemini-embedding-2` 768차원, 배치 + 재시도. 내용 해시가 같으면 다시 임베딩 안 함 (증분 색인) |
| 4 검색 | `rag/retrieve.py` | 질문에 코인이 있으면 그 코인 글로 필터 (결과 없으면 필터 풀기), 임계값 0.68, 글당 최대 2개, 상위 5개. 댓글 chunk는 본문도 통과해야 근거로 씀 |
| 5 답변 | `rag/prompt.py`, `rag/llm.py`, `rag/ask.py`, `rag/service.py` | 규칙은 system, 근거는 `<document>` 태그로 감싸고 `< > &` 이스케이프 (인젝션 방어). JSON 출력, 없는 근거 번호는 삭제, 분당 10회 제한 + 10분 캐시 |

| 측정 | 결과 |
| --- | --- |
| 임계값 0.68 | 근거 있는 질문 최저 0.712 / 근거 없는 질문 최고 0.655 사이에서 선택 (`python -m rag.tune`) |
| 종단 평가 32문항 | 잘못된 거절 0, 잘못된 출처 0, 함정 질문 10개 모두 정상 거절 |
| 프롬프트 인젝션 | 시험한 공격 모두 따르지 않음 |

- 단계별 설명: [docs/rag/](docs/rag/README.md), 측정 원본: [docs/tests/rag/](docs/tests/rag/README.md)
- 색인 명령: `docker compose exec web python -m rag.index` (수집기가 새 글은 자동 색인)

## 8. MCP tool 목록

> **한눈에**: 공식 MCP SDK로 만든 서버가 `mcp` 컨테이너에서 Streamable HTTP로 tool 6개를 제공. 모두 읽기 전용, 입력 검증·오류 형식·호출 로그를 갖춤.

| Tool | 역할 | 읽는 곳 |
| --- | --- | --- |
| `search_posts` | 키워드, 코인, 태그, 감성, 기간으로 글 목록 | SQLite |
| `get_post` | ID로 본문, 분류 이유, 댓글 | SQLite |
| `get_sentiment_stats` | 기간별 호재/악재/중립 비율, 많이 나온 코인·태그 | SQLite |
| `get_price` | 업비트 원화 현재가, 등락률 | 업비트 API |
| `detect_duplicate` | 초안과 비슷한 글 + 중복 가능성 high/medium/low | Chroma (RAG 검색 재사용) |
| `suggest_tags` | 기존 태그와 코인 추천 | SQLite |

| 요구사항 | 구현 |
| --- | --- |
| 입력 검증 | ① 스키마(SDK 자동, LLM도 제약을 봄) ② 업무 규칙(`mcp_server/validation.py`: 날짜 순서, 최대 31일, 코인 별칭 등) |
| 오류 응답 | 프로토콜 오류가 아닌 결과로 `{"error", "message"}` 반환 → LLM이 이유를 읽고 대처 |
| 호출 로그 | `logs/mcp_tools.jsonl`, 호출 1번 = 1줄 (실패·없는 tool 포함) |

- 설계 이유: [docs/mcp/](docs/mcp/README.md), 파일 구성·실행: [mcp_server/](mcp_server/README.md)

## 9. Agent 처리 흐름

> **한눈에**: 판단은 Gemini의 tool calling(수동 모드), 실행·안전장치·기록은 우리 코드([agent/runner.py](agent/runner.py)). 최대 6라운드, 같은 호출 차단, 근거 없는 숫자 검증.

```mermaid
flowchart TD
    A[질문 / AI로 점검] --> B[Gemini: tool 고르기]
    B --> C{runner 검사<br/>허용 목록 · 같은 호출 · 라운드 수}
    C -->|통과| D[MCP tool 또는 로컬 tool 실행<br/>ask_board = RAG]
    D --> E{오류?}
    E -->|복구 가능| B
    E -->|치명적| S[중단 + 실패 이유]
    E -->|없음| B
    B -->|tool 없이 최종 답| V[verify: 근거 없는 숫자 · 빠진 필수 tool]
    V --> R[답변 + 참고 글 + 사용한 tool<br/>logs/agent_runs.jsonl]
    C -->|6라운드 초과 · 반복| S
```

| 과제 요청 유형 | 주로 쓰는 tool |
| --- | --- |
| 게시판 질문 답변 | `ask_board`(RAG), `search_posts` |
| 중복 글 확인 | `detect_duplicate` → `get_post` |
| 글쓰기 보조 | `suggest_tags` |
| 댓글 요약 | `get_post` |
| 운영자 보조 | `get_post` |
| 주간 리포트 | `get_sentiment_stats`, `search_posts` |
| (추가) 시세 질문 | `get_price` |
| (추가) 범위 밖 | `reply_out_of_scope` (Gemini 1번으로 끝) |

- 결정 사항·응답 형식: [docs/agent/](docs/agent/README.md), 파일 구성: [agent/](agent/README.md)

## 10. 통합 시나리오 실행 결과

> **한눈에**: 초안 하나에 Agent가 2라운드·3.8초 동안 tool 4개를 써서 중복 수준(보통), 관련 글 5개, 개선 제목, 추천 태그, 시세 차이를 돌려줌.

- 조건: 2026-12-16 19:31, 실제 Gemini `gemini-3.5-flash-lite` + MCP
- 재현: `docker compose exec web python -m agent.try_agent --only 6`

입력 초안 (글쓰기 화면 → "AI로 점검")
```text
제목: ETF 유입 계속되면 BTC 버틸까?
본문: ETF 유입이 계속돼서 BTC가 1억 4천만 원 위에서 버틸 것 같습니다. 올려도 될까요?
```

Agent가 한 일
1. 1라운드: `detect_duplicate` + `suggest_tags` + `get_price` 동시 호출 (초안에 원화 가격이 있어서 시세도 확인)
2. 2라운드: 가장 비슷한 글을 `get_post`로 상세 확인 → 최종 답변

| 항목 | 결과 |
| --- | --- |
| 중복 가능성 | 보통(medium). 가장 비슷한 글 #10 유사도 0.761 |
| 관련 게시글 | #10 Bitcoin ETF Buyers Return With $632M in Two Days (0.761), #99 비트코인 ETF 6주 연속 유출 마감 (0.743), #72, #159, #61 |
| 제안 | 새 글로 올리기: "기존 글과 주제는 비슷하나 새로운 가격 전망과 관점을 다루고 있어 새 글로 등록하기 적합합니다." |
| 개선된 제목 | ETF 유입 지속 시 비트코인(BTC) 가격 방어 가능할까? |
| 추천 태그 | ETF, BTC |
| 시세 확인 | 초안에 적힌 1억 4천만 원은 현재 비트코인 시세와 차이가 있습니다. |
| 사용한 tool | detect_duplicate, suggest_tags, get_price, get_post |

- 중복 수준·관련 글·태그 후보 = tool 결과를 코드가 그대로 사용, Gemini는 제목과 제안 이유만 작성 ([agent/runner.py](agent/runner.py) `_build_check`)
- 화면에서 "제목에 적용", "태그에 적용" 버튼으로 바로 반영한 뒤 저장

## 11. 테스트 질문 5개와 결과

> **한눈에**: 실제 Gemini + MCP로 8문항 실행 → 8문항 모두 정상(`ok`), 요청 유형 분류 8/8 정확, 7문항이 1라운드(AI로 점검만 2라운드), 1.3~7.3초.

- 조건: 2026-12-16 19:30, `docker compose exec web python -m agent.try_agent`
- 원본: [docs/tests/agent/real_run.json](docs/tests/agent/real_run.json)

| # | 질문 | 분류된 유형 | 사용한 tool | 라운드 / 시간 | 결과 요약 |
| --- | --- | --- | --- | --- | --- |
| 1 | ETF 자금 유입 관련 뉴스 알려줘 | 게시판 질문 답변 | ask_board (RAG) | 1 / 4.1초 | 12-09 기사(#10) "이틀간 약 6억 3,200만 달러 유입", 12-14 기사(#99) "지난주 5억 7,100만 달러 유입으로 6주 유출 마감". 글마다 작성일 표시 |
| 2 | BTC랑 ETH 지금 얼마야? | 시세 질문 | get_price | 1 / 7.3초 | 업비트 기준 BTC 59,953,000원(-0.47%), ETH 1,873,000원(-0.27%) |
| 3 | 이번 주 호재/악재 비율이랑 많이 나온 코인 알려줘 | 주간 리포트 | get_sentiment_stats | 1 / 2.7초 | 12-10~12-16 분류된 글 171건: 호재 12.9%, 악재 30.4%, 중립 56.7%. 많이 나온 코인 BTC 73, ETH 12, XRP 4 |
| 4 | (181번 글 화면에서) 이 글 댓글 흐름 정리해줘 | 댓글 요약 | get_post | 1 / 3.0초 | "바닥 확인 후 보유" vs "추세 전환으로 보기 이르다"의 대립 → 단기 매도 주의, 분할 매수 제안 → 운영 계정의 자제 요청 → 초보 질문 순서로 요약 |
| 5 | 비트코인 현물 ETF에 자금이 계속 들어온다는 내용으로 새 글을 쓰려는데 비슷한 글이 이미 있어? | 중복 글 확인 | detect_duplicate | 1 / 4.1초 | 중복 수준 보통(medium), 비슷한 글 #10, #99. 다른 근거나 관점을 더하면 새 글로 올려도 된다고 제안 |

같은 실행에서 추가로 확인한 요청
- 운영자 보조 "이 글 댓글 중에 과열되거나 논쟁이 심한 게 있어?" → `get_post` 1번. demo_hodler와 demo_bear 사이의 감정적 언쟁, 중재 댓글과 자제 요청까지 보고
- 범위 밖 "오늘 점심 뭐 먹을까?" → `reply_out_of_scope`, Gemini 1번 호출로 고정 안내 문장
- 4번과 운영자 보조의 댓글 = 시연용 데모 댓글 (`python -m db.demo_comments`, 작성자 `demo_*`). 수집 뉴스에는 댓글이 없음

- 1차 실행에서 찾은 문제(지시문의 `{{ }}`, 등락률 부호 때문에 막힌 숫자 검증, RAG 근거 번호 혼동 등)와 고친 내용: [docs/tests/agent/README.md](docs/tests/agent/README.md)

## 12. 구현하며 배운 점

> 초안입니다. J가 자기 말로 고쳐 쓸 예정입니다.

- **RAG는 "검색 + 근거 검증"이 핵심**: 임계값(0.68)은 감으로 정하면 쓸모가 없고, 답할 수 있는 질문과 없는 질문을 실제로 재서 정해야 했습니다. LLM이 준 인용 번호도 코드가 다시 확인해야 합니다.
- **MCP tool = 설명과 스키마가 붙은 함수**: LLM은 docstring과 타입 제약을 보고 tool을 고릅니다. 그래서 "언제 쓰지 말지"까지 적는 것이 선택 정확도에 영향을 줍니다. 오류를 프로토콜 오류가 아니라 결과(`{error, message}`)로 돌려줘야 LLM이 이유를 읽고 대처할 수 있습니다.
- **Agent의 판단은 LLM, 안전은 코드**: tool 선택은 Gemini에 맡기되 최대 반복, 같은 호출 차단, 허용 목록, 숫자 검증은 모두 우리 루프에서 합니다. 수동 function calling을 고른 이유입니다.
- **가짜 LLM 테스트와 실제 실행은 다르다**: 가짜 LLM으로 278개 테스트가 통과했지만, 실제 Gemini 1차 실행에서 지시문의 `{{ }}`를 그대로 따라 쓰는 문제, "0.3% 하락"처럼 부호를 말로 바꾸는 문제를 처음 발견했습니다. 실행 로그(`logs/agent_runs.jsonl`)가 원인 찾기에 결정적이었습니다.
- **무료 한도는 설계 조건**: 질문당 Gemini 호출 수를 세면서 설계했습니다 (분류 호출 없애기, 범위 밖은 1번에 끝내기, 치명적 오류는 재시도 없이 중단).

## 13. 한계점과 개선 아이디어

| 한계 | 내용 | 개선 아이디어 |
| --- | --- | --- |
| 숫자 검증 | "근거에 있던 숫자인가"만 확인. 숫자를 다른 코인에 붙이는 실수는 못 잡음, 10 이하 정수는 검사 안 함 | 숫자와 대상(코인)을 같이 대조 |
| 반복 차단 | 같은 tool + 완전히 같은 인자만 막음. 인자를 조금씩 바꾸는 반복은 6라운드에서야 멈춤 | 비슷한 인자도 반복으로 판단 |
| 중복 판정 기준 | 0.85 / 0.75는 임시값 (실제 같은 ETF 유입 기사들이 0.74~0.76) | 실제 "같은 사건 다른 기사" 쌍으로 재측정 |
| 시세 범위 | 업비트 원화 코인만. 금·은·주식, 과거 가격은 못 답함 | `get_price` 확장 또는 외부 검색 tool |
| 대화 기록 | 서버 메모리에만 있음 → 재시작하면 사라지고 서버 여러 개면 공유 안 됨 | DB나 Redis에 저장 |
| 댓글 데이터 | 수집 뉴스에는 댓글이 없어 댓글 요약·운영자 보조는 데모 댓글로 시연 | 실사용 댓글로 재검증 |
| 응답 시간 | MCP 연결을 요청마다 새로 엶 | 연결 재사용 |

- 그 밖의 개선 목록: [docs/backlog.md](docs/backlog.md)
- 그 밖의 아이디어: 같은 사건 기사 묶기(`detect_duplicate` 재사용), 실패한 질문을 실행 로그에서 자동으로 테스트 케이스로 만들기

## 폴더 구조

```text
app/          Flask 웹 앱: 화면, API, 템플릿, 정적 파일
collector/    RSS 뉴스 수집 → 저장 → 번역·분류 → 색인 (30분 스케줄러 포함)
sentiment/    Gemini 한 번 호출로 한국어 번역 + 호재/악재/중립 분류
db/           SQLite 스키마, 조회·작성 함수, 데모 댓글 스크립트
rag/          문서 변환 → chunk → 임베딩 → 검색 → 출처 있는 답변
mcp_server/   게시판 기능을 MCP tool 6개로 제공 (검증, 오류, 로그)
agent/        Gemini tool calling 루프, 안전장치, 답변 검증, 실행 로그
data/         평가 데이터: RAG 질문(rag_eval.json), 감성 정답(sentiment_eval.json)
tests/        pytest (외부 API 호출 없음)
docs/         과제 원문, 설계 문서, 테스트·측정 결과
logs/         MCP·Agent·수집 로그 (커밋 안 함)
Dockerfile, docker-compose.yml   개발용 이미지와 서비스 3개 설정
```

- 폴더마다 README.md에 파일별 역할과 과제 항목 매핑

## 문서 지도

| 읽는 사람 | 문서 |
| --- | --- |
| 처음 실행 | [docs/setup-guide.md](docs/setup-guide.md) |
| 서비스 의도·구조 | [docs/overview.md](docs/overview.md), [docs/architecture.md](docs/architecture.md) |
| RAG·MCP·Agent 설계 | [docs/rag/](docs/rag/README.md), [docs/mcp/](docs/mcp/README.md), [docs/agent/](docs/agent/README.md) |
| 테스트·측정 결과 | [docs/tests/](docs/tests/README.md) |
| 진행 상황·남은 일 | [docs/roadmap.md](docs/roadmap.md), [docs/backlog.md](docs/backlog.md) |
| 전체 목록 | [docs/README.md](docs/README.md) |
