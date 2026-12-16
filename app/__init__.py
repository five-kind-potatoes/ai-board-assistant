"""Flask 앱 팩토리."""
from flask import Flask

from db.repository import create_all
from db.session import init_engine


def create_app(database_url: str | None = None) -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False  # API 응답의 한글을 그대로 보이게

    # DB 연결 → 테이블 생성. 게시글은 수집기(python -m collector.run)와 사용자가 채웁니다.
    init_engine(database_url)
    create_all()

    from app.routes.pages import bp as pages_bp
    from app.routes.api import bp as api_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp, url_prefix="/api")
    return app
