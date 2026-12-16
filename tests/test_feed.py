"""홈 피드 20개 + 더보기 (app/feed.py, GET / 와 GET /feed/more)."""
import re

from app.feed import PAGE_SIZE, feed_page, normalize


def _post(i, created, sentiment="neutral", author="collector", coins=("BTC",), bull=0):
    return {"id": i, "created_at": created, "sentiment": sentiment, "author": author, "coins": list(coins),
            "reactions": {"bullish": bull, "bearish": 0}, "comment_count": 0}


def _posts(n):
    return [_post(i, f"2026-12-16T{i // 60:02d}:{i % 60:02d}:00") for i in range(1, n + 1)]


def test_first_page_is_newest_20_with_cursor():
    page, cursor = feed_page(_posts(45))
    assert len(page) == PAGE_SIZE == 20
    assert [p["id"] for p in page[:3]] == [45, 44, 43]
    assert cursor is not None


def test_cursor_walks_all_posts_without_gaps_or_repeats():
    posts = _posts(45)
    seen, cursor = [], None
    while True:
        page, cursor = feed_page(posts, cursor=cursor)
        seen += [p["id"] for p in page]
        if cursor is None:
            break
    assert seen == list(range(45, 0, -1))


def test_new_post_after_first_page_does_not_shift_next_page():
    """수집기가 새 글을 넣어도 2페이지가 밀리지 않습니다 (커서 = 마지막 글 기준)."""
    posts = _posts(45)
    first, cursor = feed_page(posts)
    posts.append(_post(99, "2026-12-16T23:59:00"))
    second, _ = feed_page(posts, cursor=cursor)
    assert second[0]["id"] == first[-1]["id"] - 1


def test_same_time_posts_are_ordered_by_id():
    posts = [_post(i, "2026-12-16T10:00:00") for i in range(1, 26)]
    first, cursor = feed_page(posts)
    second, _ = feed_page(posts, cursor=cursor)
    assert [p["id"] for p in first + second] == list(range(25, 0, -1))


def test_tabs_and_coin_filter():
    posts = [_post(1, "2026-12-16T01:00:00", "bullish"), _post(2, "2026-12-16T02:00:00", "bearish", coins=("ETH",)),
             _post(3, "2026-12-16T03:00:00", author="student01", coins=("ETH",))]
    assert [p["id"] for p in feed_page(posts, tab="bullish")[0]] == [1]
    assert [p["id"] for p in feed_page(posts, tab="bearish")[0]] == [2]
    assert [p["id"] for p in feed_page(posts, tab="user")[0]] == [3]
    assert [p["id"] for p in feed_page(posts, coin="ETH")[0]] == [3, 2]


def test_popular_sort_uses_offset_cursor():
    posts = [_post(i, f"2026-12-16T00:{i:02d}:00", bull=i) for i in range(1, 26)]
    first, cursor = feed_page(posts, sort="popular")
    assert first[0]["id"] == 25 and cursor == "20"
    second, cursor2 = feed_page(posts, sort="popular", cursor=cursor)
    assert [p["id"] for p in second] == [5, 4, 3, 2, 1] and cursor2 is None


def test_normalize_drops_unknown_values():
    assert normalize("<script>", "btc ", "views") == ("", "BTC", "latest")


def _ids(html):
    return [int(x) for x in re.findall(r'<article class="news-item">\s*<div class="news-when">.*?href="/posts/(\d+)"', html, re.S)]


def test_home_shows_20_and_more_button(client):
    html = client.get("/").get_data(as_text=True)
    assert len(_ids(html)) == 20
    assert 'id="more-btn"' in html and "더보기" in html


def test_feed_more_returns_rest_and_no_next_cursor(client):
    html = client.get("/").get_data(as_text=True)
    cursor = re.search(r'data-cursor="([^"]+)"', html).group(1)
    res = client.get("/feed/more", query_string={"cursor": cursor})
    assert res.status_code == 200
    more = _ids(res.get_data(as_text=True))
    assert len(more) == 13 and not set(more) & set(_ids(html))     # fixture 33개 = 20 + 13
    assert res.headers["X-Next-Cursor"] == ""


def test_home_tab_filter_hides_more_button_when_few(client):
    html = client.get("/?tab=bearish").get_data(as_text=True)
    assert 'aria-current="page">악재' in html
    assert 'id="more-btn"' not in html
    assert 0 < len(_ids(html)) < 20


def test_sentiment_percentages_always_sum_to_100():
    from app.view_helpers import _percentages
    assert _percentages({"bullish": 1, "bearish": 1, "neutral": 1}) == {"bullish": 34, "bearish": 33, "neutral": 33}
    assert sum(_percentages({"bullish": 13, "bearish": 30, "neutral": 58}).values()) == 100
    assert _percentages({"bullish": 0, "bearish": 0, "neutral": 0}) == {"bullish": 0, "bearish": 0, "neutral": 0}


def test_home_mood_shows_neutral_share(client):
    html = client.get("/").get_data(as_text=True)
    m = re.search(r"호재 (\d+)%</span>\s*<span class=\"mood-neutral\">중립 (\d+)%</span>\s*<span class=\"down\">악재 (\d+)%", html)
    assert m and sum(map(int, m.groups())) == 100


def test_newer_than_returns_only_posts_above_top_with_filters():
    from app.feed import newer_than, top_key
    posts = _posts(5)
    first, _ = feed_page(posts)
    top = top_key(first)
    posts += [_post(6, "2026-12-16T23:00:00", "bullish"), _post(7, "2026-12-16T23:30:00", coins=("ETH",))]
    assert [p["id"] for p in newer_than(posts, top)] == [7, 6]
    assert [p["id"] for p in newer_than(posts, top, tab="bullish")] == [6]
    assert [p["id"] for p in newer_than(posts, top, coin="ETH")] == [7]
    assert newer_than(posts, top_key([posts[-1]])) == []


def test_new_count_and_new_fragment(client):
    html = client.get("/").get_data(as_text=True)
    top = re.search(r'data-top="([^"]+)"', html).group(1)
    assert 'id="new-pill"' in html
    assert client.get("/feed/new_count", query_string={"after": top}).get_json() == {"count": 0}
    client.post("/api/posts", json={"title": "새 글", "body": "본문", "author": "student09"})
    assert client.get("/feed/new_count", query_string={"after": top}).get_json() == {"count": 1}
    res = client.get("/feed/new", query_string={"after": top})
    assert "새 글" in res.get_data(as_text=True) and res.headers["X-Top-Key"] > top


def test_popular_sort_has_no_new_pill(client):
    assert 'id="new-pill"' not in client.get("/?sort=popular").get_data(as_text=True)
