"""수집기 테스트: 네트워크 없이 tests/fixtures/rss_sample.xml(가짜 피드)로 확인합니다."""
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from collector import normalize as nz
from collector.fetch_news import FeedError, NewsItem, parse_feed
from collector.run import collect, run_once
from collector.sources import Feed
from collector.store import save_items
from db.models import Post
from db.repository import count_posts, list_posts
from db.session import SessionLocal

SAMPLE = (Path(__file__).parent / "fixtures" / "rss_sample.xml").read_bytes()
FEED = Feed("Sample", "https://news.example.org/rss")
NOW = datetime(2026, 12, 12, 19, 0)          # KST
WEEK = timedelta(days=7)


# ---------- normalize ----------

def test_canonical_url_drops_tracking_fragment_and_trailing_slash():
    a = nz.canonical_url("HTTPS://News.Example.org/a/b/?utm_source=x&id=3&ref=tw#frag")
    assert a == "https://news.example.org/a/b?id=3"
    assert nz.canonical_url("https://news.example.org/a/b") == "https://news.example.org/a/b"


def test_excerpt_strips_html_wordpress_footer_and_cuts():
    assert nz.make_excerpt("<p>Hi &amp; bye</p><p>The post X appeared first on Y.</p>") == "Hi & bye"
    long = "Word " * 100
    ex = nz.make_excerpt(long)
    assert len(ex) <= nz.EXCERPT_MAX + 1 and ex.endswith("…") and "  " not in ex


def test_to_kst_converts_utc_and_caps_future():
    import time
    utc_2330 = time.strptime("2026-12-11 23:30:00", "%Y-%m-%d %H:%M:%S")
    assert nz.to_kst_naive(utc_2330, NOW) == datetime(2026, 12, 12, 8, 30)
    future = time.strptime("2030-01-01 00:00:00", "%Y-%m-%d %H:%M:%S")
    assert nz.to_kst_naive(future, NOW) == NOW
    assert nz.to_kst_naive(None, NOW) == NOW


def test_clean_tags_dedup_and_limit():
    assert nz.clean_tags(["Markets", "ETF", "markets", "x" * 30, "A", "B"]) == ["Markets", "ETF", "A"]


# ---------- parse_feed ----------

def test_parse_feed_keeps_recent_items_only_and_never_full_text():
    items = parse_feed(FEED, SAMPLE, NOW, WEEK)
    assert [i.title for i in items] == ["Bitcoin ETF inflows hit & extend streak",
                                        "Ethereum and Solana developers ship upgrade"]
    btc, eth = items
    assert btc.source_url == "https://news.example.org/markets/btc-etf-inflows"
    assert btc.summary == "Spot bitcoin ETFs saw $500M of net inflows."
    assert "FULL ARTICLE" not in btc.summary                 # content:encoded(전문)는 쓰지 않음
    assert btc.created_at == datetime(2026, 12, 12, 8, 30)   # UTC 23:30 → KST 08:30
    assert btc.coins == ["BTC"] and btc.tags == ["Markets", "ETF"]
    assert eth.coins == ["ETH", "SOL"]
    assert len(eth.summary) <= nz.EXCERPT_MAX


def test_parse_feed_broken_xml_raises_feed_error():
    with pytest.raises(FeedError):
        parse_feed(FEED, b"<html>not a feed", NOW, WEEK)


# ---------- store / run ----------

def _item(url, **kw):
    base = dict(title="t", summary="s", source="Sample", source_url=url,
                created_at=NOW, original_lang="en", coins=["BTC"], tags=["ETF"])
    return NewsItem(**{**base, **kw})


def test_save_items_dedups_against_db_and_within_batch(empty_app):
    first = save_items([_item("https://a/1"), _item("https://a/2"), _item("https://a/1")])
    assert (first.inserted, first.duplicates) == (2, 1)
    again = save_items([_item("https://a/2"), _item("https://a/3")])
    assert (again.inserted, again.duplicates) == (1, 1)
    assert count_posts() == 3
    with SessionLocal() as s:
        post = s.query(Post).filter_by(source_url="https://a/3").one()
        assert post.author == "collector" and post.sentiment == "neutral" and not post.is_ai_summary
        assert post.sentiment_status == "pending"          # 분류 전 표시 (진짜 중립과 구분)
        assert post.body == post.summary and [c.symbol for c in post.coins] == ["BTC"]


def test_collect_survives_one_failing_feed(empty_app):
    def fake_fetch(feed, now, age):
        if feed.name == "Broken":
            raise FeedError("Broken: 다운로드 실패")
        return parse_feed(feed, SAMPLE, now, timedelta(days=3650))

    report = collect([Feed("Broken", "https://x"), FEED], fetch=fake_fetch)
    assert report.inserted == 3 and len(report.feed_errors) == 1
    assert collect([FEED], fetch=fake_fetch).inserted == 0          # 두 번째 실행: 전부 중복
    assert [p.source for p in list_posts()] == ["Sample"] * 3


def test_run_once_indexes_new_posts_with_fake_embedder(empty_app, tmp_path, monkeypatch):
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setenv("EMBED_MIN_INTERVAL_SEC", "0")
    monkeypatch.setattr("collector.run.fetch_feed", lambda f, n, a: parse_feed(f, SAMPLE, n, timedelta(days=3650)))
    first = run_once(fake=True, feeds=[FEED])
    assert first.inserted == 3 and first.index_summary.startswith("추가 3,") and not first.index_failed
    assert first.sentiment_summary.startswith("분류 3/3건")                 # 저장 직후 가짜 분류기로 분류
    second = run_once(fake=True, feeds=[FEED])
    assert second.inserted == 0 and "건너뜀 3" in second.index_summary   # 새 글이 없으면 임베딩 호출 0


def test_home_and_api_work_with_empty_db(empty_app):
    client = empty_app.test_client()
    assert client.get("/").status_code == 200
    assert client.get("/api/posts").get_json() == []


def test_run_once_classification_failure_keeps_posts(empty_app, monkeypatch):
    """분류가 한도 초과로 멈춰도 수집은 성공하고, 글은 pending으로 남아 다음 회차를 기다립니다."""
    from rag.llm import FakeLLM, LLMError
    monkeypatch.setattr("collector.run.fetch_feed", lambda f, n, a: parse_feed(f, SAMPLE, n, timedelta(days=3650)))
    llm = FakeLLM(LLMError("Gemini API 오류 429", retryable=True, code=429))
    report = run_once(index=False, feeds=[FEED], sentiment_llm=llm)
    assert report.inserted == 3 and "중단" in report.sentiment_summary
    assert {p.sentiment_status for p in list_posts()} == {"pending"}


# ---------- 30분 스케줄러 ----------

def test_scheduler_runs_every_30_minutes_without_overlap(monkeypatch):
    from collector.scheduler import build_scheduler
    monkeypatch.delenv("COLLECT_INTERVAL_MINUTES", raising=False)
    job = build_scheduler(run=lambda: None, start_now=False).get_jobs()[0]
    assert job.trigger.interval == timedelta(minutes=30)
    assert job.max_instances == 1 and job.coalesce


def test_scheduler_interval_has_floor(monkeypatch):
    from collector.scheduler import interval_minutes
    monkeypatch.setenv("COLLECT_INTERVAL_MINUTES", "1")
    assert interval_minutes() == 10                     # RSS·Gemini 한도 보호용 최소 10분


def test_collect_job_survives_errors(caplog):
    from collector.scheduler import collect_job

    def boom():
        raise RuntimeError("feed down")
    collect_job(run=boom)                               # 예외가 밖으로 나오지 않음 → 스케줄러 유지
    assert "회차 실패" in caplog.text
