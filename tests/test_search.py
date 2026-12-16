"""Notebook 검색 HTTP 경로(2026-12-16 요청 1·4).

- POST /api/rag/search: 기존 RAG 색인(Chroma 조각 벡터)으로 질의와 의미가 가까운 Notebook을 점수 순으로(목록 화면).
- GET /api/posts/search: 키워드(제목·본문·Sticky Memo)·Page Flags(모두 포함)·기간(KST 날짜)으로 거른 Notebook(MCP search_notes).
가짜 embedding·임시 MongoDB DB·tmp Chroma만 쓴다."""
import os
import uuid
from datetime import datetime, timezone

import pytest

from board import create_app

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")
needs_mongo = pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")


class TopicEmbed:
    """'TCP'/'핸드셰이크'가 든 글은 같은 방향, 'B+'가 든 글은 다른 방향, 나머지는 셋째 방향."""

    def __init__(self):
        self.fail_query = False

    def _vec(self, text):
        if "TCP" in text or "핸드셰이크" in text:
            return [1.0, 0.05, 0.0]
        if "B+" in text or "인덱스" in text:
            return [0.0, 1.0, 0.05]
        return [0.05, 0.0, 1.0]

    def documents(self, items):
        return [self._vec(t) for _, t in items]

    def query(self, text):
        if self.fail_query:
            raise RuntimeError("embedding 장애")
        return self._vec(text)


@pytest.fixture
def app(tmp_path):
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    embed = TopicEmbed()
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True, "RAG_EMBED": embed,
                      "RAG_CHROMA_DIR": str(tmp_path / "chroma"), "UPLOAD_DIR": str(tmp_path / "up")})
    app.embed = embed
    yield app
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


def make(web, title, body, tags=()):
    return web.post("/api/posts", json={"title": title, "body": body, "tags": list(tags)}).get_json()


# --- 의미 검색(목록 화면) ---

@needs_mongo
def test_semantic_search_returns_notebooks_by_rag_similarity_with_one_row_per_notebook(app):
    web = app.test_client()
    tcp = make(web, "TCP 연결", "# 연결\nTCP 3-way handshake\n\n# 종료\nTCP FIN 교환", ["Network"])
    idx = make(web, "인덱스", "B+ 트리 구조", ["DB"])
    make(web, "요리", "김치찌개", [])
    res = web.post("/api/rag/search", json={"question": "핸드셰이크 과정"})
    assert res.status_code == 200
    data = res.get_json()
    assert [r["id"] for r in data["results"]] == [tcp["id"]]  # 조각 여러 개여도 Notebook 하나, 기준 미만은 제외
    assert data["results"][0]["title"] == "TCP 연결" and data["results"][0]["score"] >= data["min_score"]
    assert idx["id"] not in {r["id"] for r in data["results"]}


@needs_mongo
def test_semantic_search_empty_result_is_200_with_empty_list(app):
    web = app.test_client()
    make(web, "TCP 연결", "TCP 3-way handshake")
    data = web.post("/api/rag/search", json={"question": "B+ 인덱스"}).get_json()
    assert data["results"] == []


@needs_mongo
@pytest.mark.parametrize("payload", [None, {}, {"question": "  "}, {"question": 3}, {"question": "x" * 1001},
                                     {"question": "a", "extra": 1}])
def test_semantic_search_rejects_bad_input(app, payload):
    assert app.test_client().post("/api/rag/search", json=payload).status_code == 400


@needs_mongo
def test_semantic_search_embedding_failure_is_503_without_details(app):
    web = app.test_client()
    make(web, "TCP 연결", "TCP 3-way handshake")
    app.embed.fail_query = True
    res = web.post("/api/rag/search", json={"question": "TCP"})
    assert res.status_code == 503 and "embedding" not in res.get_json()["error"]["message"]


@needs_mongo
def test_semantic_search_skips_notebooks_deleted_from_store_but_left_in_index(app):
    web = app.test_client()
    tcp = make(web, "TCP 연결", "TCP 3-way handshake")
    app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["posts"].delete_many({})  # 색인만 남은 상태
    assert web.post("/api/rag/search", json={"question": "TCP"}).get_json()["results"] == []
    assert tcp["id"]


def test_semantic_search_without_rag_is_503(tmp_path):
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    res = app.test_client().post("/api/rag/search", json={"question": "TCP"})
    assert res.status_code == 503 and "GEMINI_API_KEY" in res.get_json()["error"]["message"]


# --- 키워드·Page Flags·기간 검색(MCP search_notes가 부르는 경로) ---

def set_created(app, post_id, iso):
    from bson import ObjectId
    app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["posts"].update_one(
        {"_id": ObjectId(post_id)}, {"$set": {"created_at": datetime.fromisoformat(iso).astimezone(timezone.utc)}})


@needs_mongo
def test_keyword_flags_and_kst_date_range_filter_notebooks(app):
    web = app.test_client()
    a = make(web, "TCP 연결", "3-way handshake (a+b)", ["Network", "TCP"])
    b = make(web, "UDP", "비연결 전송", ["Network"])
    c = make(web, "인덱스", "B+ 트리", ["DB"])
    web.post(f"/api/posts/{b['id']}/comments", json={"author": "me", "body": "TCP와 비교하면 handshake가 없다"})
    set_created(app, a["id"], "2026-12-14T23:30:00+09:00")  # KST 12-14
    set_created(app, b["id"], "2026-12-15T00:10:00+09:00")  # KST 12-15 (UTC로는 12-14)
    set_created(app, c["id"], "2026-12-16T09:00:00+09:00")

    def ids(query):
        res = web.get("/api/posts/search" + query)
        assert res.status_code == 200, res.get_json()
        return [p["id"] for p in res.get_json()["posts"]]

    assert ids("?q=handshake") == [b["id"], a["id"]]  # 본문·Sticky Memo 모두, 최신순
    assert ids("?q=HANDSHAKE&tag=TCP") == [a["id"]]  # 대소문자 무시, Page Flags는 모두 포함
    assert ids("?tag=Network&tag=TCP") == [a["id"]]
    assert ids("?q=(a%2Bb)") == [a["id"]]  # 정규식 문자는 글자 그대로
    assert ids("?from=2026-12-15&to=2026-12-15") == [b["id"]]  # 날짜는 KST 하루 전체
    assert ids("?to=2026-12-14") == [a["id"]]
    assert ids("?from=2026-12-15") == [c["id"], b["id"]]
    assert ids("?q=없는말") == []
    row = web.get("/api/posts/search?q=handshake&limit=1").get_json()
    assert len(row["posts"]) == 1 and row["total"] == 2
    first = row["posts"][0]
    assert set(first) >= {"id", "title", "author", "tags", "created_at", "comment_count", "excerpt"}
    assert "handshake" in first["excerpt"] or "handshake" in first["title"]


@needs_mongo
@pytest.mark.parametrize("query", ["?q=" + "x" * 101, "?tag=" + "x" * 31, "?tag=a&tag=b&tag=c&tag=d", "?from=2026-13-01",
                                   "?from=20261201", "?from=2026-12-16&to=2026-12-15", "?limit=0", "?limit=51",
                                   "?limit=abc", "?unknown=1", "?q=a&q=b", "?q=%20%20"])
def test_search_rejects_bad_query(app, query):
    res = app.test_client().get("/api/posts/search" + query)
    assert res.status_code == 400 and res.get_json()["error"]["message"]


@needs_mongo
def test_search_extreme_dates_and_non_ascii_digit_limit_are_not_500(app):
    """검토 후속 2: 표현 가능한 마지막·첫 날짜는 범위 끝을 열어 두고 정상 처리, '²' 같은 비ASCII 숫자 limit은 400."""
    web = app.test_client()
    a = make(web, "TCP", "본문")
    for query in ("?to=9999-12-31", "?to=9999-12-30", "?from=0001-01-01", "?from=0001-01-01&to=9999-12-31",
                  "?from=9999-12-31", "?to=0001-01-01"):
        res = web.get("/api/posts/search" + query)
        assert res.status_code == 200, (query, res.get_json())
    assert [p["id"] for p in web.get("/api/posts/search?to=9999-12-31").get_json()["posts"]] == [a["id"]]
    assert web.get("/api/posts/search?from=9999-12-31").get_json()["posts"] == []
    assert web.get("/api/posts/search?to=0001-01-01").get_json()["posts"] == []
    for limit in ("%C2%B2", "%D9%A3", "+5", "5.0", "05a", "１"):  # ², 아랍 숫자 3, 부호, 소수, 전각 1
        res = web.get("/api/posts/search?limit=" + limit)
        assert res.status_code == 400 and "limit" in res.get_json()["error"]["message"], limit
    assert web.get("/api/posts/search?limit=05").status_code == 200


@needs_mongo
def test_search_route_does_not_shadow_get_by_id(app):
    web = app.test_client()
    a = make(web, "TCP", "본문")
    assert web.get(f"/api/posts/{a['id']}").get_json()["title"] == "TCP"
    assert web.get("/api/posts/search").get_json()["total"] == 1  # 조건 없음 = 전체(limit 적용)
