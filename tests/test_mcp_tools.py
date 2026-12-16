"""MCP tool 테스트. 진짜 MCP 프로토콜로 호출합니다 (mcp.Client에 서버 객체를 넘기면 네트워크 없이 연결됨).

- DB: conftest의 app fixture (임시 SQLite + 고정 글 33개)
- 시세: 가짜 TickerCache (업비트 호출 안 함)
- 임베딩: FakeEmbedder + 임시 Chroma (Gemini 호출 안 함)
"""
import json

import anyio
import chromadb
import pytest
from mcp import Client

from app.market import MarketUnavailable
from mcp_server.errors import ToolFailure
from mcp_server.server import Deps, build_server
from mcp_server.tool_log import ToolCallLogger
from mcp_server.tools.writing import CallLimiter, SimilarSearch
from rag.chunking import chunk_documents
from rag.documents import load_documents_from_db
from rag.embedding import EmbeddingError, FakeEmbedder
from rag.index import open_collection, sync_index

EXPECTED_TOOLS = {"search_posts", "get_post", "get_price", "get_sentiment_stats", "detect_duplicate", "suggest_tags"}


class FakeCache:
    def __init__(self, rows=None, error=None, stale=False):
        self.rows, self.error, self.stale = rows, error, stale

    def get(self):
        if self.error:
            raise self.error
        return {"source": "upbit", "fetched_at": 1797_000_000_000, "stale": self.stale, "tickers": self.rows}


def ticker(symbol, price):
    return {"symbol": symbol, "name": symbol, "tv_symbol": "", "price": price, "change_pct": 1.5,
            "change_price": 100, "volume_krw_24h": 1e9, "high": price + 1, "low": price - 1}


@pytest.fixture
def chroma_col(app, tmp_path):
    """고정 글 33개를 가짜 임베딩으로 색인한 임시 컬렉션."""
    emb = FakeEmbedder()
    col = open_collection(chromadb.PersistentClient(path=str(tmp_path / "chroma")), emb)
    sync_index(chunk_documents(load_documents_from_db()), emb, col)
    return emb, col


@pytest.fixture
def server(app, tmp_path, chroma_col):
    emb, col = chroma_col
    deps = Deps(
        ticker_cache=FakeCache([ticker("BTC", 140_000_000), ticker("ETH", 5_000_000)]),
        similar_search=SimilarSearch(embedder=emb, open_col=lambda e: col),
    )
    return build_server(deps, tool_logger=ToolCallLogger(str(tmp_path / "mcp_tools.jsonl")))


def call(server, name, args=None):
    """tool 하나를 MCP로 호출하고 (실패 여부, JSON 결과)를 돌려줍니다."""
    async def run():
        async with Client(server) as c:
            return await c.call_tool(name, args or {})
    r = anyio.run(run)
    return r.is_error, json.loads(r.content[0].text)


def log_lines(server):
    return [json.loads(line) for line in server.tool_logger.path.read_text(encoding="utf-8").splitlines()]


# ---------- 목록과 스키마 ----------

def test_lists_six_read_only_tools_with_schema(server):
    async def run():
        async with Client(server) as c:
            return (await c.list_tools()).tools
    tools = {t.name: t for t in anyio.run(run)}
    assert set(tools) == EXPECTED_TOOLS
    for t in tools.values():
        assert t.description and t.annotations.read_only_hint is True
    # 타입 힌트의 제약이 JSON Schema로 나가서 LLM도 볼 수 있음
    assert tools["get_post"].input_schema["properties"]["post_id"]["minimum"] == 1
    assert tools["get_post"].input_schema["required"] == ["post_id"]


# ---------- search_posts ----------

def test_search_by_keyword(server):
    err, data = call(server, "search_posts", {"query": "ETF"})
    assert not err and data["count"] >= 2
    assert all("ETF" in (p["title"] + p["summary"]) or "ETF" in p["tags"] for p in data["posts"])
    assert "body" not in data["posts"][0]             # 목록에는 본문이 없음 (get_post로)


def test_search_by_coin_alias_and_sentiment(server):
    err, data = call(server, "search_posts", {"coin": "이더리움", "sentiment": "bullish", "limit": 20})
    assert not err and data["filters"]["coin"] == "ETH"
    assert data["posts"] and all("ETH" in p["coins"] and p["sentiment"] == "bullish" for p in data["posts"])


def test_search_by_period_and_tag(server):
    err, data = call(server, "search_posts", {"tag": "규제", "date_from": "2026-12-05", "date_to": "2026-12-11", "limit": 20})
    assert not err and data["count"] == 4
    err, data = call(server, "search_posts", {"date_from": "2030-01-01", "date_to": "2030-01-02"})
    assert not err and data["count"] == 0


@pytest.mark.parametrize("args, phrase", [
    ({"limit": 50}, "limit"),                                    # 스키마(1겹)
    ({"sentiment": "moon"}, "sentiment"),                        # 스키마(1겹)
    ({"date_from": "2026-12-11", "date_to": "2026-12-01"}, "늦습니다"),   # 업무 규칙(2겹)
    ({"date_from": "2026-01-01", "date_to": "2026-12-01"}, "최대 31일"),
    ({"query": "a b c d e f"}, "5개"),
])
def test_search_rejects_bad_input(server, args, phrase):
    err, data = call(server, "search_posts", args)
    assert err and data["error"] == "invalid_input" and phrase in data["message"]


# ---------- get_post ----------

def test_get_post_with_comments(server):
    err, data = call(server, "get_post", {"post_id": 3, "max_comments": 2})
    assert not err and data["id"] == 3
    assert len(data["comments"]) == 2 and data["comments_omitted"] == 3
    assert {"body", "tags", "coins", "sentiment", "sentiment_reason"} <= set(data)


def test_get_post_not_found_and_bad_id(server):
    err, data = call(server, "get_post", {"post_id": 9999})
    assert err and data["error"] == "not_found"
    err, data = call(server, "get_post", {"post_id": 0})
    assert err and data["error"] == "invalid_input"
    err, data = call(server, "get_post", {})
    assert err and data["error"] == "invalid_input"


# ---------- get_sentiment_stats ----------

def test_sentiment_stats_counts_only_classified(server, app):
    from db.models import Post
    from db.session import SessionLocal
    with SessionLocal() as s:                       # 한 글을 "분류 대기"로 바꾸면 비율에서 빠져야 함
        s.get(Post, 1).sentiment_status = "pending"
        s.commit()
    err, data = call(server, "get_sentiment_stats", {"date_from": "2026-12-05", "date_to": "2026-12-11"})
    assert not err
    assert data["total_posts"] == 33 and data["classified_posts"] == 32 and data["unclassified_posts"] == 1
    assert sum(data["counts"].values()) == 32
    assert data["top_coins"][0]["symbol"] == "BTC"


def test_sentiment_stats_empty_period_has_no_ratio(server):
    err, data = call(server, "get_sentiment_stats", {"date_from": "2030-01-01", "date_to": "2030-01-07", "coin": "BTC"})
    assert not err and data["total_posts"] == 0 and data["ratio_pct"]["bullish"] is None


# ---------- get_price ----------

def test_get_price_alias_and_dedupe(server):
    err, data = call(server, "get_price", {"symbols": ["비트코인", "btc"]})
    assert not err and [p["symbol"] for p in data["prices"]] == ["BTC"]
    assert data["prices"][0]["price"] == 140_000_000 and data["currency"] == "KRW"


def test_get_price_unsupported_coin(server):
    err, data = call(server, "get_price", {"symbols": ["PEPE"]})
    assert err and data["error"] == "invalid_input" and "BTC" in data["message"]


def test_get_price_upstream_down(server):
    server_deps_cache = FakeCache(error=MarketUnavailable("HTTPError: 429"))
    s = build_server(Deps(ticker_cache=server_deps_cache, similar_search=object()), tool_logger=server.tool_logger)
    err, data = call(s, "get_price")
    assert err and data["error"] == "upstream_unavailable" and "업비트" in data["message"]


# ---------- detect_duplicate ----------

def test_duplicate_of_existing_post_is_high(server):
    from db.repository import get_post
    p = get_post(1)
    err, data = call(server, "detect_duplicate", {"title": p.title, "body": p.summary})
    assert not err
    assert data["candidates"][0]["post_id"] == 1 and data["duplicate_level"] == "high"
    assert "댓글" in data["recommendation"]


def test_duplicate_unrelated_draft_is_low(server):
    err, data = call(server, "detect_duplicate",
                     {"title": "오늘 점심 메뉴 고민", "body": "김치찌개와 된장찌개 중에서 무엇을 먹을지 고민하고 있습니다."})
    assert not err and data["duplicate_level"] == "low"


def test_duplicate_input_rules(server):
    err, data = call(server, "detect_duplicate", {"title": "제목", "body": "짧음"})
    assert err and data["error"] == "invalid_input" and "body" in data["message"]


def test_duplicate_rate_limit_and_upstream_errors(app, tmp_path):
    class Broken(FakeEmbedder):
        def embed_query(self, text):
            raise EmbeddingError("한도 초과", retryable=True, code=429)

    col = open_collection(chromadb.PersistentClient(path=str(tmp_path / "c")), FakeEmbedder())
    col.add(ids=["x"], embeddings=[[0.1] * FakeEmbedder().dim], documents=["x"], metadatas=[{"post_id": 1}])
    search = SimilarSearch(embedder=Broken(), open_col=lambda e: col, limiter=CallLimiter(1))
    s = build_server(Deps(ticker_cache=FakeCache([]), similar_search=search),
                     tool_logger=ToolCallLogger(str(tmp_path / "log.jsonl")))
    draft = {"title": "비트코인 전망", "body": "ETF 자금이 계속 들어오고 있습니다."}
    err, data = call(s, "detect_duplicate", draft)
    assert err and data["error"] == "rate_limited" and "Gemini" in data["message"]      # Gemini 429
    err, data = call(s, "detect_duplicate", draft)
    assert err and data["error"] == "rate_limited" and "초 뒤" in data["message"]        # 우리 한도(분당 1회)


# ---------- suggest_tags ----------

def test_suggest_tags_from_existing_vocab_and_coins(server):
    err, data = call(server, "suggest_tags", {
        "title": "이더리움 ETF 승인 기대감",
        "body": "SEC 규제 완화 기대로 ETF 자금이 들어오고 있습니다. 솔라나도 같이 오를지 궁금합니다.",
    })
    assert not err
    tags = [t["tag"] for t in data["tags"]]
    assert tags[0] == "ETF" and "규제" in tags
    assert data["coins"] == ["ETH", "SOL"]


def test_suggest_tags_no_match_gives_note(server):
    err, data = call(server, "suggest_tags", {"title": "점심 메뉴", "body": "김치찌개"})
    assert not err and data["tags"] == [] and data["note"]


# ---------- 로그와 오류 형식 ----------

def test_every_call_is_logged_including_schema_failures(server):
    call(server, "get_post", {"post_id": 1})
    call(server, "get_post", {"post_id": "abc"})
    call(server, "no_such_tool", {})
    call(server, "detect_duplicate", {"title": "긴 본문 테스트", "body": "가" * 3000})
    lines = log_lines(server)
    assert [(l["tool"], l["status"]) for l in lines] == [
        ("get_post", "ok"), ("get_post", "error"), ("no_such_tool", "error"), ("detect_duplicate", "ok")]
    assert lines[1]["error_code"] == "invalid_input" and lines[2]["error_code"] == "not_found"
    assert len(lines[3]["args"]["body"]) < 300            # 긴 인자는 잘라서 기록
    assert all({"ts", "call_id", "duration_ms"} <= set(l) for l in lines)


def test_crash_is_hidden_from_caller_but_logged(server, monkeypatch):
    import mcp_server.tools.posts as posts
    monkeypatch.setattr(posts, "get_post", lambda *a: 1 / 0)
    err, data = call(server, "get_post", {"post_id": 1})
    assert err and data["error"] == "internal" and "ZeroDivision" not in data["message"]
    assert "ZeroDivisionError" in log_lines(server)[-1]["detail"]


def test_tool_failure_codes_are_known():
    with pytest.raises(AssertionError):
        ToolFailure("oops", "x")
