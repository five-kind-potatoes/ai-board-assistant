# 로드맵

> **한눈에**
> - 과제 Day 1~5 모두 완료 (2026-12-16), 각 Day의 "확인" 기준 충족
> - 과제 뒤 UI 정리(CoinBrief 로고, 뉴스룸 홈)까지 완료
> - 남은 일: RAG 평가셋을 실제 뉴스 기준으로 다시 만들기, 중복 기준 재측정, 확장 기능 → 아래 "과제 이후"와 [backlog.md](backlog.md)

## 진행 결과

| Day | 과제 목표 | 결과 | 근거 |
| --- | --- | --- | --- |
| 1 | 게시판 웹앱 기본 | 완료 (PR #1) | 목록·상세·작성·댓글 API와 화면 |
| 2 | LLM 연결, RAG 준비 | 완료 (PR #2, #3) | Gemini 호출, 문서 변환·청킹, 실제 뉴스 수집·번역·분류 |
| 3 | RAG 질의응답 | 완료 (PR #2) | `POST /api/rag/ask`, 출처 있는 답변 |
| 4 | MCP tool | 완료 (PR #4) | tool 6개, 실제 Docker 확인 |
| 5 | Agent, 통합 시나리오 | 완료 (PR #5) | 실제 Gemini 8문항 모두 정상, "AI로 점검" |
| 이후 | UI 정리 | 완료 (PR #6) | CoinBrief 로고, 뉴스룸 홈, 20개 + 더보기 |

## Day 1: 게시판 웹앱 기본 구현

- [x] SQLite 스키마 (`db/models.py`: posts, comments, tags, post_tags, post_coins)
- [x] seed data 33개로 시작 → 실제 수집 뉴스로 교체 (33개는 테스트 fixture `tests/fixtures/posts.json`으로만 남김)
- [x] API: 목록, 상세, 작성, 댓글 (+ 반응). 입력 검증과 오류 응답
- [x] 화면: 목록(작성자·태그·작성일), 상세, 작성

## Day 2: LLM API 연결과 RAG 준비

- [x] Gemini 직접 호출 (google-genai, `rag/llm.py`)
- [x] 게시글 → RAG 문서 변환, 코인 별칭 정규화 ([docs/rag/01](rag/01-documents.md))
- [x] chunk 분할 (`rag/chunking.py`)
- [x] 수집기: RSS 3곳 → 중복 제거 → 저장 → Chroma 증분 색인 (`python -m collector.run`)
- [x] 수집기: 30분 주기 (compose `collector` 서비스 + APScheduler)
- [x] 번역 + 감성 분류: Gemini 1번 호출, 10건 묶음 (`sentiment/`). 새 글부터 번역
- [x] 감성 분류 평가: 30건 정답 라벨 → 정확도 90% ([docs/tests/sentiment](tests/sentiment/README.md))

## Day 3: RAG 질의응답 구현

- [x] 임베딩 생성과 Chroma 저장 (`rag/embedding.py`, `rag/index.py`)
- [x] top-k 검색, 유사도 미달이면 "근거 부족" (`rag/retrieve.py`, 임계값 0.68)
- [x] `POST /api/rag/ask`: 답변 + 참고 게시글 ID, 제목
- [x] 실제 뉴스로 답변·인젝션 방어 확인 (12-12)

## Day 4: MCP tool 구현

- [x] `search_posts`, `get_post`, `suggest_tags`, `get_price`, `get_sentiment_stats`, `detect_duplicate`
- [x] 입력 검증, 오류 응답, 호출 로그
- [x] 테스트(`tests/test_mcp_tools.py`)와 확인 스크립트(`python -m mcp_server.try_tools`)

## Day 5: Agent와 통합 시나리오 구현

- [x] 요청 유형 6가지 + 시세 + 범위 밖 ([docs/agent](agent/README.md))
- [x] 최대 반복, 같은 호출 차단, 실패 이유 반영, 사용 tool 표시, 실행 로그
- [x] `POST /api/agent/run`, 챗봇 팝업 연결, 작성 화면 "AI로 점검"
- [x] 실제 Gemini로 Docker 확인 (8문항, [real_run.json](tests/agent/real_run.json))
- [x] README: 테스트 질문 5개와 결과, 한계점 / 배운 점은 J가 고쳐 쓰는 중

## 과제 이후

- [x] UI 정리 (12-16): CoinBrief 로고·파랑 포인트 색, 뉴스룸 홈(탭·많이 본 뉴스·코인), 20개 + 더보기, "새 소식 N개" 알림
- [x] 문서·파일 정리 (12-16)
- [ ] RAG 평가 질문(`data/rag_eval.json`)을 실제 뉴스 기준으로 다시 만들고 임계값 재측정
- [ ] `detect_duplicate` 중복 기준(0.85 / 0.75) 재측정
- [ ] 30분 수집 장기 안정화, 무료 API 한도 관리
- [ ] 주식, 금, 은, 부동산으로 확장
- [ ] 실시간 채팅방 (종토방)
- 세부 개선 목록: [backlog.md](backlog.md)
