# 로드맵

과제의 1주 진행 흐름에 맞춘 계획입니다. 끝난 항목은 `[x]`로 바꿉니다.

## Day 0: 스캐폴딩

- [x] 폴더 구조와 폴더별 README
- [x] docs (과제 원문, 개요, 아키텍처, 로드맵)
- [x] 더미 데이터로 동작하는 홈 화면 (게이지, 피드, 챗봇 팝업 스텁)
- [x] 전체 패키지 목록(requirements.txt)과 Docker 개발 환경
- [x] 홈 피드 개편 (하이라이트, 인기 소식, 키워드 이슈, 필터, 날짜별 속보, 마켓)
- [x] 게시글 상세 화면, 댓글 작성과 호재/악재 반응

## Day 1: 게시판 웹앱 기본 구현

- [x] SQLite 스키마 (SQLAlchemy `db/models.py`: posts, comments, tags, post_tags, post_coins)
- [x] seed data 33개 → 실제 수집 뉴스로 교체 (더미는 테스트 fixture `tests/fixtures/posts.json`으로만 남김)
- [x] API: 목록, 상세, 작성, 댓글 (+ 반응). 입력 검증과 오류 응답
- [x] 화면: 목록(홈 피드, 작성자·태그·작성일), 상세, 작성
- [ ] prices 테이블은 시세 수집(Day 2 이후)과 함께
- 확인: 목록, 상세, 작성, 댓글 API와 화면이 동작한다

## Day 2: LLM API 연결과 RAG 준비

- [x] Gemini 단순 호출 (google-genai 직접 호출, `rag/llm.py`)
- [x] 감성 분류 프롬프트 (structured output, JSON, 인젝션 방어) — `sentiment/`
- [x] 번역 프롬프트 (감성 분류와 한 번 호출로 합침, 새 글부터)
- [x] 게시글 → RAG 문서 변환 (제목, 본문, 태그, 댓글), 코인 별칭 정규화 ([docs/rag/01](rag/01-documents.md))
- [x] chunk 분할 (`rag/chunking.py`)
- [x] collector: RSS 3개에서 수집 → 중복 제거 → 저장 → Chroma 증분 색인 (`python -m collector.run`)
- [x] collector: 30분 주기 실행 (별도 compose 서비스 + APScheduler, `collector/scheduler.py`)
- [x] collector: 감성 분류 (Flash-Lite 10건 묶음 호출, 실패 글은 다음 회차에 재시도)
- [ ] 감성 분류 평가셋 30건 라벨링 후 실측 (`python -m sentiment.evaluate`)
- [x] collector: 번역 (Flash-Lite, 감성 분류와 같은 호출. 예전 글은 `--translate-recent N`으로만)
- [ ] 실제 뉴스 기준으로 `data/rag_eval.json` 다시 만들고 임계값 재측정
- 확인: 단순 LLM 호출이 되고, 게시글을 RAG 문서로 변환한다

## Day 3: RAG 질의응답 구현

- [x] embedding 생성과 Chroma 저장 (`rag/embedding.py`, `rag/index.py`)
- [x] top-k 검색, 유사도 기준 미달이면 "근거 부족" 답변 (`rag/retrieve.py`)
- [x] `POST /api/rag/ask`: 답변 + 참고 게시글 ID, 제목
- [ ] 챗봇 팝업을 API에 연결
- 확인: 질문에 대해 관련 게시글과 출처 있는 답변이 나온다

## Day 4: MCP tool 구현

- [x] `search_posts`, `get_post`, `suggest_tags` (+ `get_price`, `get_sentiment_stats`, `detect_duplicate`)
- [x] 입력값 검증, 오류 응답, 호출 로그
- [x] tool 테스트 코드(`tests/test_mcp_tools.py`)와 로컬 스크립트(`python -m mcp_server.try_tools`)
- 확인: 게시글 검색, 상세 조회, 태그 추천 등 tool 3개가 동작한다

## Day 5: Agent와 통합 시나리오 구현

- [x] 요청 유형 분류 (6가지 + 시세 + 범위 밖, [docs/agent](agent/README.md))
- [x] 최대 반복 횟수, 같은 tool 반복 방지, 실패 이유 반영, 사용 tool 표시, 실행 로그
- [x] `POST /api/agent/run`, 챗봇 팝업 연결
- [x] 작성 화면 "AI로 점검" 버튼
- [x] 실제 Gemini로 Docker 확인 (8문항, [real_run.json](tests/agent/real_run.json))
- [x] README 완성: 테스트 질문 5개와 결과, 배운 점(초안, J가 고쳐 쓸 예정), 한계점
- 확인: 브라우저에서 Agent가 tool을 사용해 최종 제안을 만든다

## 과제 이후

미뤄 둔 UI/UX 개선은 [backlog.md](backlog.md)에 모아 둡니다.

- [x] UI 정리 (12-16): Astryx neutral 테마 토큰, CoinBrief 로고·파랑 포인트 색, AI 장식·긴 안내 문구 제거,
      홈 뉴스룸 레이아웃(탭·많이 본 뉴스·코인), 피드 20개 + 더보기, 새 소식 N개 알림, 호재/중립/악재 비율 표시


- 30분 주기 실제 수집 안정화, 무료 API 한도 관리
- 주식, 금, 은, 부동산으로 확장
- 실시간 채팅방 (종토방)
