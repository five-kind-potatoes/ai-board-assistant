# db/ : 데이터베이스

> **한눈에**: SQLite + SQLAlchemy(ORM). **과제 6. 게시판 데이터**. `DATABASE_URL`만 바꾸면 PostgreSQL로 이전 가능하게 ORM 사용.

| 파일 | 내용 |
| --- | --- |
| `models.py` | 테이블 정의: `posts`, `comments`, `tags`, `post_tags`, `post_coins` |
| `session.py` | DB 연결. `DATABASE_URL` → 없으면 `DATABASE_PATH`의 SQLite 파일 (기본 `db/coin_feed.db`) |
| `repository.py` | 조회·작성 함수와 입력 검증 (`ValidationError` → API 400). 웹 라우트와 MCP tool이 같이 씀 |
| `upgrade.py` | 예전 DB에 새 컬럼만 추가 (Alembic 대신, 앱 시작 때 자동) |
| `demo_comments.py` | 시연용 데모 댓글 넣기 (작성자 `demo_*`). 수집 뉴스에는 댓글이 없어서 댓글 요약·운영자 보조 시연에 사용 |

## 테이블

```text
posts ──< comments            글 하나에 댓글 여러 개
posts ──< post_tags >── tags  글과 태그는 다대다
posts ──< post_coins          관련 코인 심볼 (BTC, ETH ...)
```

| 테이블 | 주요 컬럼 |
| --- | --- |
| `posts` | id, title, summary, body, author, created_at |
| | 감성: sentiment(`bullish`/`bearish`/`neutral`), sentiment_status, sentiment_reason, sentiment_model, sentiment_at, sentiment_attempts |
| | 원문: source, source_url(unique, 수집 중복 제거 기준), original_lang, title_original, summary_original |
| | 화면: reaction_bullish, reaction_bearish, is_ai_summary("AI 번역" 표시), is_featured("주요 소식") |
| `comments` | id, post_id, author, body, created_at |
| `tags` / `post_tags` | id, name(unique) / post_id, tag_id |
| `post_coins` | post_id, symbol |

`sentiment_status` 값

| 값 | 뜻 |
| --- | --- |
| `pending` | 수집됐지만 아직 분류 전 (sentiment는 임시 neutral) |
| `llm` | LLM이 분류함 (이유·모델·시각 저장) |
| `user` | 사용자가 글쓰기에서 직접 고름 (다시 분류 안 함) |
| `failed` | 여러 번 실패 → 더 호출하지 않음 |

- 시간은 한국 시간(KST), 시간대 정보 없이 저장
- 수집 글의 body = 발췌문 (원문 전문은 저장 안 함)

## 명령

```powershell
docker compose exec web python -m collector.run        # 게시글 채우기 (앱은 테이블만 만들고 글은 넣지 않음)
docker compose exec web python -m db.demo_comments     # 시연용 데모 댓글
docker compose down -v                                 # DB·색인 볼륨까지 초기화 (수집한 글이 사라짐, 주의)
```

- `*.db` 파일은 커밋하지 않음. Docker에서는 `db-data` 볼륨(`/data/db/coin_feed.db`)
