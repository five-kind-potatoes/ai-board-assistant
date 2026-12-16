# collector/ : 뉴스 수집

> **한눈에**: RSS 3곳 → 저장(URL 중복 제거) → 번역 + 호재/악재 분류 → 증분 색인. `collector` 컨테이너가 30분마다 자동 실행. **과제 6. 게시판 데이터** (게시글 공급원).

```text
RSS 3개 (sources.py)
  → 받기·파싱 (fetch_news.py: requests + feedparser)
  → 다듬기 (normalize.py: URL 정규화, HTML 제거, 300자 발췌, KST 변환, 태그)
  → 코인 찾기 (rag/aliases.py find_coins 재사용)
  → 저장 (store.py: source_url 기준 중복 제거)
  → 증분 색인 (rag/index.py run_index: 해시가 같은 chunk는 임베딩 API를 다시 부르지 않음)
```

| 파일 | 내용 |
| --- | --- |
| `sources.py` | 수집할 RSS 목록 (CoinDesk, Decrypt, CryptoSlate). 바꾸려면 여기만 고침 |
| `normalize.py` | 네트워크·DB 없는 순수 함수 (테스트하기 쉬움) |
| `fetch_news.py` | 피드 다운로드와 파싱 → `NewsItem` 목록. 실패는 `FeedError` |
| `store.py` | `NewsItem` → `posts` 테이블. 이미 있는 URL은 건너뜀 |
| `run.py` | 한 번 실행 (`run_once`): 수집 → 저장 → 호재/악재 분류 → 색인 |
| `scheduler.py` | 30분마다 `run_once` (compose의 `collector` 서비스). 겹쳐 돌지 않음, 오류가 나도 다음 회차 계속 |

## 실행

```powershell
docker compose exec web python -m collector.run                # 수집 + 호재/악재 분류 + 색인
docker compose exec web python -m collector.run --no-index     # 색인 빼고
docker compose exec web python -m collector.run --no-classify  # 분류 빼고 (새 글은 pending으로 남음)
docker compose exec web python -m collector.run --fake         # 분류·색인 모두 가짜 (키 불필요)
```

결과는 화면과 `logs/collector.log`에 남습니다.

자동 수집은 `docker compose up -d`로 뜨는 `collector` 컨테이너가 합니다 (`docker compose logs -f collector`로 확인).
알아 둘 점: 웹과 수집기가 서로 다른 프로세스에서 같은 SQLite·Chroma 폴더를 씁니다. SQLite는 짧은 쓰기 잠금을 기다려 주고,
Chroma는 웹이 읽기만 하므로 지금 규모에서는 문제가 없지만, 동시 쓰기가 많아지면 PostgreSQL·Chroma 서버 모드로 옮깁니다.

## 지키는 것

- **본문 전문은 저장하지 않습니다.** RSS `<description>`을 300자 안에서 자른 발췌, 제목, 원문 링크만 씁니다. 일부 피드가 주는 `content:encoded`(전문)는 일부러 읽지 않습니다.
- 약관에서 자동 수집·AI 활용을 명시적으로 금지한 매체(예: Cointelegraph)는 넣지 않습니다.
- 피드 하나가 실패해도 나머지는 계속 수집합니다. 색인이 실패해도 저장한 글은 남고, 다음 실행 때 해시 비교로 따라잡습니다.
- 저장 직후 `sentiment/`가 LLM 한 번 호출로 한국어 번역 + 호재/악재 분류를 합니다. 원문은 `title_original`, `summary_original`에 남습니다.
- 분류·번역 전 글은 `sentiment_status=pending`입니다 ([sentiment/README.md](../sentiment/README.md)).
