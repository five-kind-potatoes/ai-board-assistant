# db/ : 데이터베이스

SQLite 스키마와 접근 코드입니다. **과제 6. 게시판 데이터**에 해당합니다.

SQLAlchemy(ORM)를 씁니다. 지금은 SQLite 파일 하나지만, 나중에 PostgreSQL로 옮길 때 `DATABASE_URL`만 바꾸면 되게 하려는 선택입니다.

| 파일 | 내용 |
| --- | --- |
| `models.py` | 테이블 정의: `posts`, `comments`, `tags`, `post_tags`, `post_coins` |
| `session.py` | DB 연결. `DATABASE_URL` → 없으면 `DATABASE_PATH`의 SQLite 파일 (기본 `db/coin_feed.db`) |
| `repository.py` | 조회·작성 함수와 입력값 검증 (`ValidationError` → API 400). 라우트와 나중의 MCP tool이 함께 씀 |

## 테이블

```text
posts ──< comments            글 하나에 댓글 여러 개
posts ──< post_tags >── tags  글과 태그는 다대다
posts ──< post_coins          관련 코인 심볼 (BTC, ETH ...)
```

| 테이블 | 주요 컬럼 |
| --- | --- |
| `posts` | id, title, summary, body, author, sentiment, reaction_bullish, reaction_bearish, is_ai_summary, is_featured, source, source_url(unique, 수집 중복 제거용), original_lang, created_at |
| `comments` | id, post_id, author, body, created_at |
| `tags` / `post_tags` | id, name(unique) / post_id, tag_id |
| `post_coins` | post_id, symbol |

시간은 한국 시간(KST)으로 저장합니다.

## 명령

앱이 시작될 때 테이블만 만듭니다 (`create_all`). 게시글은 수집기(`python -m collector.run`)와 사용자가 채웁니다.

`*.db` 파일은 커밋하지 않습니다. Docker에서는 `db-data` 볼륨(`/data/db/coin_feed.db`)에 저장됩니다.
