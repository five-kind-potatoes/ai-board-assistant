"""시세 tool: get_price. 마켓 탭과 같은 업비트 공개 API(키 불필요)를 씁니다 (app/market.py)."""
from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.market import MARKET_COINS, MarketUnavailable
from mcp_server import validation as v
from mcp_server.errors import ToolFailure
from mcp_server.tool_log import KST

SUPPORTED = [c["symbol"] for c in MARKET_COINS]


def get_price(cache, symbols: list[str] | None = None) -> dict:
    """cache: app.market.TickerCache. 서버 프로세스 하나에 하나를 만들어 같이 씁니다 (3초 캐시)."""
    wanted = [v.coin_symbol(s, SUPPORTED) for s in symbols] if symbols else SUPPORTED
    wanted = list(dict.fromkeys(wanted))              # "BTC", "비트코인"처럼 같은 코인이 두 번 와도 한 번만
    try:
        payload = cache.get()
    except MarketUnavailable as e:
        # 한 번도 성공한 적이 없을 때만 여기로 옴. 실패 이유는 Agent가 답변에 그대로 쓸 수 있게 한국어로.
        raise ToolFailure("upstream_unavailable", f"지금 업비트 시세를 가져올 수 없습니다. ({e})") from None
    rows = {r["symbol"]: r for r in payload["tickers"]}
    prices = [
        {k: rows[s][k] for k in ("symbol", "name", "price", "change_pct", "change_price", "high", "low", "volume_krw_24h")}
        for s in wanted if s in rows
    ]
    return {
        "source": "upbit",
        "currency": "KRW",
        "fetched_at": datetime.fromtimestamp(payload["fetched_at"] / 1000, KST).isoformat(timespec="seconds"),
        "stale": payload["stale"],         # True면 업비트가 잠깐 실패해서 마지막으로 받은 값 (몇 초~몇 분 전)
        "change_basis": "전일 종가(KST 0시) 대비",
        "prices": prices,
    }


def register(server, deps, read_only) -> None:
    @server.tool(name="get_price", annotations=read_only)
    def _get_price(
        symbols: Annotated[
            list[Annotated[str, Field(max_length=20)]] | None,
            Field(description=f"코인 기호나 이름 목록. 비우면 전체. 지원: {', '.join(SUPPORTED)}", max_length=10),
        ] = None,
    ) -> dict:
        """업비트 원화(KRW) 현재가와 전일 대비 등락률, 고가·저가, 24시간 거래대금을 가져옵니다.
        "BTC 지금 얼마야?" 같은 시세 질문이나, 글에 적힌 가격이 현재와 맞는지 확인할 때 쓰세요.
        쓰지 마세요: 과거 가격이나 앞으로의 가격 예측(이 tool은 지금 값만 줌), 지원 목록에 없는 코인."""
        return get_price(deps.ticker_cache, symbols)
