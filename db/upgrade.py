"""이미 있는 DB에 새 컬럼만 추가하는 작은 업그레이드 (Alembic 대신).

왜 필요한가:
  Base.metadata.create_all()은 "없는 테이블"만 만들고, 이미 있는 테이블에 새 컬럼은 넣지 않습니다.
  그래서 Post에 감성 컬럼을 추가하면, 예전 DB 파일에서는 "no such column" 오류가 납니다.
  `docker compose down -v`로 DB를 지우면 해결되지만, 그러면 이미 모은 실제 뉴스가 사라지고
  RSS에 지금 남아 있는 기사만 다시 들어옵니다. 그래서 빠진 컬럼만 ALTER TABLE로 채워 넣습니다.

한계:
  컬럼 "추가"만 합니다. 이름 변경, 삭제, 타입 변경은 못 합니다. 그런 변경이 잦아지면 Alembic으로 옮깁니다.
"""
import logging

from sqlalchemy import inspect, text

logger = logging.getLogger("db.upgrade")

# (테이블, 컬럼, SQL 타입과 기본값). 기존 행에는 DEFAULT 값이 들어갑니다.
# SQLite와 PostgreSQL 양쪽에서 통하는 타입만 씁니다.
ADDED_COLUMNS = [
    ("posts", "sentiment_status", "VARCHAR(10) NOT NULL DEFAULT 'pending'"),
    ("posts", "sentiment_reason", "VARCHAR(200)"),
    ("posts", "sentiment_model", "VARCHAR(60)"),
    ("posts", "sentiment_at", "TIMESTAMP"),
    ("posts", "sentiment_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("posts", "title_original", "VARCHAR(200)"),
    ("posts", "summary_original", "TEXT"),
]


def add_missing_columns(engine) -> list[str]:
    """빠진 컬럼을 추가하고, 추가한 컬럼 이름 목록을 돌려줍니다. 여러 번 실행해도 안전합니다 (멱등)."""
    insp = inspect(engine)
    added = []
    with engine.begin() as conn:
        for table, column, ddl in ADDED_COLUMNS:
            if not insp.has_table(table):
                continue                       # 새 DB: create_all이 이미 모든 컬럼으로 만들었음
            existing = {c["name"] for c in insp.get_columns(table)}
            if column in existing:
                continue
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
            added.append(column)
            logger.info("DB 업그레이드: %s.%s 추가", table, column)
        if "sentiment_status" in added:
            # 기존 글의 상태를 정합니다. 수집 글은 지금까지 전부 임시 neutral이었으므로 pending(분류 대상),
            # 사용자 글은 작성자가 직접 고른 값이므로 user(LLM이 건드리지 않음).
            conn.execute(text("UPDATE posts SET sentiment_status = 'user' WHERE author <> 'collector'"))
        if "title_original" in added:
            # 지금까지의 수집 글은 번역 전(영어)이므로, 현재 제목·발췌가 곧 원문입니다.
            conn.execute(text("UPDATE posts SET title_original = title, summary_original = summary "
                              "WHERE author = 'collector'"))
    return added
