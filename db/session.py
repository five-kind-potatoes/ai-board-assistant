"""DB 연결.

- DATABASE_URL이 있으면 그대로 씁니다 (나중에 PostgreSQL: postgresql+psycopg://...).
- 없으면 DATABASE_PATH의 SQLite 파일을 씁니다 (기본 db/coin_feed.db).
"""
import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

engine = None
SessionLocal = sessionmaker(expire_on_commit=False)


def database_url() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    path = Path(os.getenv("DATABASE_PATH", "db/coin_feed.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


def init_engine(url: str | None = None):
    """엔진을 만들고 세션 팩토리에 연결합니다. 앱 시작과 테스트에서 호출합니다."""
    global engine
    engine = create_engine(url or database_url())
    if engine.dialect.name == "sqlite":
        # SQLite는 기본으로 외래 키 제약을 끄고 있어서 켜 줍니다 (ON DELETE CASCADE 동작).
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    SessionLocal.configure(bind=engine)
    return engine
