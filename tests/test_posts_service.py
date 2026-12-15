"""글 작성·수정 업무 경계(검증 → 저장 → RAG 갱신). HTTP API와 향후 MCP 도구가 같이 쓸 자리다.

실제 MongoDB·Chroma 대신 가짜 저장소와 기록용 RAG 동기화를 쓴다.
"""
from unittest.mock import Mock

import pytest

from board import create_app
from board.posts_service import create_post, update_post
from board.posts_validation import ValidationError

POST_ID = "a" * 24


class FakeStore:
    def __init__(self, existing=None):
        self.posts = dict(existing or {})
        self.calls = []

    def create(self, fields):
        self.calls.append(("create", fields))
        post = {"id": POST_ID, **fields, "comments": []}
        self.posts[POST_ID] = post
        return post

    def update(self, post_id, fields):
        self.calls.append(("update", post_id, fields))
        if post_id not in self.posts:
            return None
        self.posts[post_id] = {**self.posts[post_id], **fields}
        return self.posts[post_id]


class RecordingRag:
    def __init__(self, store, events):
        self.store, self.events = store, events

    def post_changed(self, post_id):
        # 저장이 끝난 뒤에 색인을 맞추는지 확인하려고 이 시점의 저장 상태를 함께 남긴다.
        self.events.append(("rag", post_id, post_id in self.store.posts))


def test_create_validates_then_stores_then_syncs_rag():
    store = FakeStore()
    events = []
    rag = RecordingRag(store, events)
    post = create_post(store, rag, {"title": "  인덱스  ", "body": "B+ 트리", "tags": [" DB ", "DB"]})
    assert store.calls == [("create", {"title": "인덱스", "body": "B+ 트리", "tags": ["DB"], "author": "unknown"})]
    assert events == [("rag", POST_ID, True)]
    assert post["id"] == POST_ID


@pytest.mark.parametrize("data", [None, {"title": "", "body": "본문"}, {"title": "t", "body": "b", "tags": ["a"] * 4},
                                  {"title": "t", "body": "b", "source": "doc.md"}])
def test_invalid_create_raises_without_store_or_rag(data):
    store = FakeStore()
    rag = Mock()
    with pytest.raises(ValidationError):
        create_post(store, rag, data)
    assert store.calls == []
    rag.post_changed.assert_not_called()


def test_create_works_when_rag_is_off():
    store = FakeStore()
    assert create_post(store, None, {"title": "t", "body": "b"})["id"] == POST_ID


def test_update_keeps_saved_author_and_syncs_rag():
    store = FakeStore({POST_ID: {"id": POST_ID, "title": "old", "body": "old", "tags": [], "author": "me"}})
    events = []
    post = update_post(store, RecordingRag(store, events), POST_ID, {"title": "new", "body": "new body"})
    assert store.calls == [("update", POST_ID, {"title": "new", "body": "new body", "tags": []})]
    assert post["author"] == "me"
    assert events == [("rag", POST_ID, True)]


def test_update_missing_post_returns_none_without_rag():
    store = FakeStore()
    rag = Mock()
    assert update_post(store, rag, POST_ID, {"title": "t", "body": "b"}) is None
    rag.post_changed.assert_not_called()


def test_invalid_update_raises_without_store_or_rag():
    store = FakeStore({POST_ID: {"id": POST_ID}})
    rag = Mock()
    with pytest.raises(ValidationError):
        update_post(store, rag, POST_ID, {"title": "t", "body": ""})
    assert store.calls == []
    rag.post_changed.assert_not_called()


# --- 기존 HTTP 계약은 그대로: 같은 경계를 거쳐 상태 코드·응답을 유지한다 ---

def http_app(store):
    app = create_app({"TESTING": True})
    app.extensions["post_store"] = store
    app.extensions["rag_sync"] = Mock()
    return app


def test_http_create_and_update_keep_contract_and_sync_rag():
    store = FakeStore()
    app = http_app(store)
    client = app.test_client()
    created = client.post("/api/posts", json={"title": "t", "body": "b", "tags": ["x"]})
    assert created.status_code == 201 and created.json["id"] == POST_ID
    updated = client.put(f"/api/posts/{POST_ID}", json={"title": "t2", "body": "b2"})
    assert updated.status_code == 200 and updated.json["title"] == "t2"
    assert [c.args for c in app.extensions["rag_sync"].post_changed.call_args_list] == [(POST_ID,), (POST_ID,)]


def test_http_errors_keep_status_and_skip_rag():
    app = http_app(FakeStore())
    client = app.test_client()
    bad = client.post("/api/posts", json={"title": "", "body": "b"})
    assert bad.status_code == 400 and "error" in bad.json
    missing = client.put(f"/api/posts/{POST_ID}", json={"title": "t", "body": "b"})
    assert missing.status_code == 404
    app.extensions["rag_sync"].post_changed.assert_not_called()
