# AGENTS.md

이 레포에서 작업하는 AI 에이전트(와 사람)를 위한 안내입니다. 작업 전에 읽어주세요.

## 이 레포는 무엇인가

- 1주 개인 과제 "AI 응용한 게시판 도우미"입니다. 목표는 **RAG, MCP, Agent를 직접 구현하며 배우는 것**입니다. 웹 프레임워크는 최소로만 씁니다.
- 서비스 이름은 **CoinBrief**, 코인 뉴스 피드 게시판입니다. 30분마다 뉴스를 모아 한국어로 번역·요약하고 호재/악재를 분류하며, AI 도우미가 RAG와 MCP tool로 답합니다.
- 먼저 읽을 것: [README.md](README.md) → [docs/architecture.md](docs/architecture.md) → 작업할 폴더의 README와 [docs/](docs/README.md)의 기술별 문서. 과제 요구사항의 기준은 [docs/assignment.md](docs/assignment.md)입니다.

## 반드시 지킬 것

- **비밀값 금지**: `.env`, API 키, 토큰을 커밋하거나 코드·로그·문서에 쓰지 않습니다. 새 환경 변수는 `.env.example`에 빈 값으로만 추가합니다. 공개 레포입니다.
- `*.db`, `chroma/`, `logs/*.log`, `logs/*.jsonl`은 커밋하지 않습니다.
- `docs/assignment.md`는 과제 원문입니다. 수정하지 않습니다.
- 원문 기사 전문을 저장하거나 노출하지 않습니다. 요약/번역과 원문 링크만 씁니다.
- 사용자에게 보이는 모든 화면에 "참고용, 투자 조언 아님" 문구가 보여야 합니다 (`base.html` 상속).
- 학습용 과제입니다. 사용자가 원리를 이해할 수 있게, 큰 프레임워크 기능 하나로 흐름을 숨기기보다 단계가 보이는 코드를 선호합니다.

## 규칙

- 언어: 문서와 UI 문구는 한국어, 코드·식별자·커밋 메시지는 영어.
- Python 3.11+, Flask, SQLite, Chroma, google-genai (Gemini 직접 호출, RAG는 LangChain 없이 직접 구현).
- 폴더 역할을 지킵니다. 라우트(`app/routes/`)는 얇게, DB는 `db/`, RAG는 `rag/`, tool은 `mcp_server/`, 판단 로직은 `agent/`.
- 감성 값은 `bullish` / `bearish` / `neutral` (화면 표시는 호재/악재/중립). 색은 호재=빨강, 악재=파랑. 브랜드 파랑은 호재/악재 배지 안에 쓰지 않습니다.
- 임베딩 모델을 바꾸지 않습니다 (바꾸면 전체 재색인).
- MCP tool은 입력값 검증, 오류 응답, 호출 로그를 반드시 갖습니다. Agent는 최대 반복, 반복 호출 방지, 실패 이유 반영, 사용 tool 표시, 실행 로그를 반드시 갖습니다.
- 개발과 실행은 Docker 컨테이너 안에서 합니다 ([docs/setup-guide.md](docs/setup-guide.md)). 패키지를 추가하면 `requirements.txt`에 단계 주석과 함께 넣습니다.
- 기능을 추가하면 `tests/`에 테스트를 추가하고 `pytest`가 통과하는지 확인합니다.
- 작업이 끝나면 `docs/roadmap.md` 체크박스, 해당 폴더 README, `docs/tests/`의 테스트 수를 갱신합니다.
- 문서는 두괄식(맨 위 "한눈에")과 개조식(짧은 항목, 표)으로 씁니다. 명령은 VS Code 터미널(PowerShell)에서 바로 복사해 실행되게 적습니다.
