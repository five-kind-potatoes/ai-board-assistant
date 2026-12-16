import pytest

from app import create_app
from tests.fixtures.load import insert_fixture_posts


@pytest.fixture
def empty_app(tmp_path):
    """게시글이 하나도 없는 새 DB. 실제 첫 실행(수집 전)과 같은 상태입니다."""
    app = create_app(database_url=f"sqlite:///{tmp_path / 'test.db'}")
    app.config.update(TESTING=True)
    return app


@pytest.fixture
def app(empty_app):
    """테스트마다 새 SQLite 파일에 고정 fixture 글 33개(tests/fixtures/posts.json)를 넣습니다."""
    insert_fixture_posts()
    return empty_app


@pytest.fixture
def client(app):
    return app.test_client()
