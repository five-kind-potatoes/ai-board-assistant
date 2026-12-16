"""마켓 탭 테스트: 업비트는 실제로 부르지 않고 가짜 응답으로 확인합니다."""
import pytest
import requests

from app.market import MARKET_COINS, MarketUnavailable, TickerCache, fetch_tickers


def upbit_item(market, price=1000.0, rate=0.0123):
    return {"market": market, "trade_price": price, "signed_change_rate": rate,
            "signed_change_price": price * rate, "acc_trade_price_24h": 5e10,
            "high_price": price * 1.05, "low_price": price * 0.95}


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, response):
        self.response, self.calls = response, []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_market_has_ten_krw_coins_with_tradingview_symbols():
    assert len(MARKET_COINS) == 10
    assert MARKET_COINS[0] == {"symbol": "BTC", "name": "비트코인", "market": "KRW-BTC", "tv_symbol": "UPBIT:BTCKRW"}


def test_fetch_tickers_one_request_keeps_order_and_converts_percent():
    # 업비트가 순서를 섞어 보내도 MARKET_COINS 순서로 돌려줘야 합니다.
    payload = [upbit_item(c["market"]) for c in reversed(MARKET_COINS)]
    session = FakeSession(FakeResponse(payload))
    rows = fetch_tickers(session)
    assert len(session.calls) == 1 and session.calls[0]["markets"].count("KRW-") == 10
    assert [r["symbol"] for r in rows] == [c["symbol"] for c in MARKET_COINS]
    assert rows[0]["change_pct"] == 1.23 and rows[0]["tv_symbol"] == "UPBIT:BTCKRW"


@pytest.mark.parametrize("response", [
    requests.ConnectionError("down"),
    FakeResponse({"error": {"name": "too_many_requests"}}, status=429),
    FakeResponse([{"market": "KRW-BTC"}]),          # 필드가 빠진 응답 (형식 변경)
])
def test_fetch_tickers_wraps_failures(response):
    with pytest.raises(MarketUnavailable):
        fetch_tickers(FakeSession(response))


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_cache_reuses_result_within_ttl_and_refreshes_after():
    calls, clock = [], Clock()
    cache = TickerCache(fetch=lambda: calls.append(1) or [{"symbol": "BTC"}], ttl=3, clock=clock)
    cache.get(); clock.now += 2.9; cache.get()
    assert len(calls) == 1
    clock.now += 0.2
    assert cache.get()["stale"] is False and len(calls) == 2


def test_cache_serves_stale_rows_when_upbit_fails_later():
    results = [[{"symbol": "BTC"}], MarketUnavailable("429")]

    def fetch():
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    clock = Clock()
    cache = TickerCache(fetch=fetch, ttl=3, clock=clock)
    first = cache.get()
    clock.now += 10
    second = cache.get()
    assert second["stale"] is True and second["tickers"] == first["tickers"]


def test_cache_raises_when_never_succeeded():
    def fetch():
        raise MarketUnavailable("down")

    with pytest.raises(MarketUnavailable):
        TickerCache(fetch=fetch).get()


def test_api_tickers_ok(app, client):
    app.extensions["ticker_cache"] = TickerCache(fetch=lambda: [{"symbol": "BTC", "price": 1}])
    data = client.get("/api/market/tickers").get_json()
    assert data["source"] == "upbit" and data["tickers"][0]["symbol"] == "BTC"


def test_api_tickers_503_when_upbit_down(app, client):
    def fetch():
        raise MarketUnavailable("down")

    app.extensions["ticker_cache"] = TickerCache(fetch=fetch)
    res = client.get("/api/market/tickers")
    assert res.status_code == 503 and res.get_json()["error"] == "upstream_unavailable"


def test_market_page_lists_coins_and_tradingview_attribution(client):
    html = client.get("/market").get_data(as_text=True)
    assert "마켓" in html and "리플" in html and 'data-tv="UPBIT:SUIKRW"' in html
    assert "tradingview-widget-copyright" in html and "market.js" in html


def test_nav_has_market_tab(client):
    html = client.get("/").get_data(as_text=True)
    assert 'href="/market"' in html
