"""과제 필수 API 테스트: 정상 동작, 입력 검증, 오류 응답."""
import pytest


def test_fixture_has_at_least_30_posts(client):
    posts = client.get("/api/posts").get_json()
    assert len(posts) >= 30
    first = posts[0]
    for field in ["id", "title", "author", "tags", "created_at", "coins", "sentiment", "comment_count"]:
        assert field in first
    assert posts == sorted(posts, key=lambda p: p["created_at"], reverse=True)


def test_list_posts_filters(client):
    eth = client.get("/api/posts?coin=eth").get_json()
    assert eth and all("ETH" in p["coins"] for p in eth)
    etf = client.get("/api/posts?tag=ETF").get_json()
    assert etf and all("ETF" in p["tags"] for p in etf)
    assert len(client.get("/api/posts?limit=5").get_json()) == 5
    assert client.get("/api/posts?limit=0").status_code == 400


def test_get_post_with_comments(client):
    post = client.get("/api/posts/3").get_json()
    assert post["title"] and len(post["comments"]) == post["comment_count"] > 0
    assert {"author", "body", "created_at"} <= post["comments"][0].keys()


def test_get_post_not_found(client):
    res = client.get("/api/posts/9999")
    assert res.status_code == 404 and res.get_json()["error"] == "not_found"


def test_create_post(client):
    res = client.post("/api/posts", json={
        "title": "ETF 유입 계속될까?", "body": "유입 규모가 줄고 있어서 궁금합니다.",
        "author": "tester", "tags": "질문, ETF, #ETF", "coins": ["btc"], "sentiment": "bullish",
    })
    assert res.status_code == 201
    post = res.get_json()
    assert sorted(post["tags"]) == sorted(["질문", "ETF"]) and post["coins"] == ["BTC"]
    assert post["is_ai_summary"] is False and post["comments"] == []
    assert client.get(f"/api/posts/{post['id']}").get_json()["title"] == "ETF 유입 계속될까?"
    assert client.get("/api/posts?limit=1").get_json()[0]["id"] == post["id"]


@pytest.mark.parametrize("payload, message", [
    ({"body": "본문", "author": "a"}, "제목"),
    ({"title": "  ", "body": "본문", "author": "a"}, "제목"),
    ({"title": "t", "body": "본문"}, "작성자"),
    ({"title": "x" * 201, "body": "본문", "author": "a"}, "200자"),
    ({"title": "t", "body": "본문", "author": "a", "tags": ["a", "b", "c", "d", "e", "f"]}, "5개"),
    ({"title": "t", "body": "본문", "author": "a", "sentiment": "moon"}, "sentiment"),
    ({"title": 123, "body": "본문", "author": "a"}, "문자열"),
])
def test_create_post_validation(client, payload, message):
    res = client.post("/api/posts", json=payload)
    assert res.status_code == 400
    body = res.get_json()
    assert body["error"] == "invalid_input" and message in body["message"]


def test_create_post_requires_json(client):
    res = client.post("/api/posts", data="title=x")
    assert res.status_code == 400 and "JSON" in res.get_json()["message"]


def test_create_comment(client):
    res = client.post("/api/posts/2/comments", json={"author": "tester", "body": "좋은 소식이네요"})
    assert res.status_code == 201 and res.get_json()["id"]
    comments = client.get("/api/posts/2").get_json()["comments"]
    assert comments[-1]["body"] == "좋은 소식이네요"


def test_create_comment_errors(client):
    assert client.post("/api/posts/2/comments", json={"author": "", "body": "x"}).status_code == 400
    assert client.post("/api/posts/2/comments", json={"author": "a", "body": "x" * 1001}).status_code == 400
    assert client.post("/api/posts/9999/comments", json={"author": "a", "body": "x"}).status_code == 404


def test_reaction_persists(client):
    before = client.get("/api/posts/1").get_json()["reactions"]["bearish"]
    res = client.post("/api/posts/1/reactions", json={"type": "bearish"})
    assert res.status_code == 200 and res.get_json()["bearish"] == before + 1
    assert client.get("/api/posts/1").get_json()["reactions"]["bearish"] == before + 1
    assert client.post("/api/posts/1/reactions", json={"type": "moon"}).status_code == 400
    assert client.post("/api/posts/9999/reactions", json={"type": "bullish"}).status_code == 404


def test_agent_endpoint_rejects_bad_input(client):
    # (정상 흐름은 tests/test_agent.py)
    assert client.post("/api/agent/run", json={"request": "x"}).status_code == 400
