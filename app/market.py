"""마켓 탭 시세: 업비트 공개 시세 API(키 불필요)에서 원화 현재가를 받아옵니다.

왜 서버를 거치나요?
- 업비트는 브라우저에서 직접 부른 요청(Origin 헤더가 붙은 요청)을 10초에 1회로 제한합니다.
  그래서 브라우저 -> 우리 Flask(/api/market/tickers) -> 업비트 순서로 받습니다.
- 업비트 시세 REST 한도는 IP당 초당 10회입니다 (https://global-docs.upbit.com/reference/rate-limits).
  코인 10개를 요청 1번에 묶고, 결과를 CACHE_SECONDS 동안 재사용하므로
  브라우저 탭을 여러 개 열어도 업비트 호출은 최대 3초에 1번입니다.

시세는 DB에 저장하지 않습니다. MCP 단계에서 수집기가 같은 fetch_tickers()로
30분마다 prices 테이블에 스냅숏을 남기도록 붙일 예정입니다.
"""
import logging
import threading
import time

import requests

logger = logging.getLogger(__name__)

UPBIT_TICKER_URL = "https://api.upbit.com/v1/ticker"
CACHE_SECONDS = 3
TIMEOUT_SECONDS = 5

# 대표 코인 10개 (업비트 원화 마켓에 상장된 것만, 2026-12-12 확인. BNB는 원화 마켓에 없어 제외)
# tv_symbol은 TradingView 차트 위젯에 넘길 심볼입니다.
MARKET_COINS = [
    {"symbol": "BTC", "name": "비트코인"},
    {"symbol": "ETH", "name": "이더리움"},
    {"symbol": "XRP", "name": "리플"},
    {"symbol": "SOL", "name": "솔라나"},
    {"symbol": "DOGE", "name": "도지코인"},
    {"symbol": "ADA", "name": "에이다"},
    {"symbol": "TRX", "name": "트론"},
    {"symbol": "LINK", "name": "체인링크"},
    {"symbol": "AVAX", "name": "아발란체"},
    {"symbol": "SUI", "name": "수이"},
]
for _coin in MARKET_COINS:
    _coin["market"] = f"KRW-{_coin['symbol']}"         # 업비트 마켓 코드
    _coin["tv_symbol"] = f"UPBIT:{_coin['symbol']}KRW"  # TradingView 심볼


class MarketUnavailable(Exception):
    """업비트에서 시세를 받지 못했을 때 (네트워크 오류, 429, 응답 형식 변경 등)."""


def _to_row(coin: dict, raw: dict) -> dict:
    """업비트 응답 한 줄 -> 화면/API에 필요한 필드만. 등락률은 % 단위 (0.0117 -> 1.17)."""
    return {
        "symbol": coin["symbol"],
        "name": coin["name"],
        "tv_symbol": coin["tv_symbol"],
        "price": raw["trade_price"],
        "change_pct": round(raw["signed_change_rate"] * 100, 2),   # 전일 종가 대비 (업비트 기준 KST 0시)
        "change_price": raw["signed_change_price"],
        "volume_krw_24h": raw["acc_trade_price_24h"],
        "high": raw["high_price"],
        "low": raw["low_price"],
    }


def fetch_tickers(session=requests) -> list[dict]:
    """업비트를 한 번 호출해 MARKET_COINS 순서대로 시세를 돌려줍니다. 캐시 없음."""
    markets = ",".join(c["market"] for c in MARKET_COINS)
    try:
        resp = session.get(UPBIT_TICKER_URL, params={"markets": markets}, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        by_market = {item["market"]: item for item in resp.json()}
        return [_to_row(c, by_market[c["market"]]) for c in MARKET_COINS if c["market"] in by_market]
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        raise MarketUnavailable(f"업비트 시세 조회 실패: {type(e).__name__}: {e}") from None


class TickerCache:
    """마지막 성공 결과를 CACHE_SECONDS 동안 재사용합니다.

    업비트가 잠깐 실패하면 마지막 성공 값을 stale=True로 돌려줘서 화면이 비지 않게 합니다.
    한 번도 성공한 적이 없으면 MarketUnavailable을 그대로 올립니다.
    """

    def __init__(self, fetch=fetch_tickers, ttl=CACHE_SECONDS, clock=time.time):
        self._fetch, self._ttl, self._clock = fetch, ttl, clock
        self._lock = threading.Lock()   # 동시에 들어온 요청이 업비트를 여러 번 부르지 않도록
        self._rows, self._fetched_at = None, 0.0

    def get(self) -> dict:
        with self._lock:
            now = self._clock()
            if self._rows is not None and now - self._fetched_at < self._ttl:
                return self._payload(stale=False)
            try:
                self._rows, self._fetched_at = self._fetch(), now
                return self._payload(stale=False)
            except MarketUnavailable as e:
                logger.warning("%s", e)
                if self._rows is None:
                    raise
                return self._payload(stale=True)

    def _payload(self, stale: bool) -> dict:
        return {
            "source": "upbit",
            "fetched_at": int(self._fetched_at * 1000),   # ms (브라우저 Date에 바로 넣기 쉽게)
            "stale": stale,
            "tickers": self._rows,
        }
