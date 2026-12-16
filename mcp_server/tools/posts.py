"""게시글 조회 tool: search_posts, get_post, get_sentiment_stats. 모두 SQLite만 읽습니다 (Gemini 호출 없음)."""
from collections import Counter
from datetime import timedelta
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import func, or_, select

from db.models import Post, PostCoin, Tag
from db.repository import comment_to_dict, post_to_dict
from db.session import SessionLocal
from mcp_server import validation as v
from mcp_server.errors import ToolFailure
from mcp_server.schema import Coin, Day, Opt

SUMMARY_PREVIEW = 160     # 목록에서는 요약을 이 길이까지만 (LLM 입력 절약)
BODY_MAX = 4000           # get_post 본문 최대 길이
CLASSIFIED = ("llm", "user")   # 감성이 확정된 글. pending/failed는 아직 neutral 임시값이라 통계에서 뺌


def _preview(post: Post) -> dict:
    """목록용 짧은 표현. 상세가 필요하면 Agent가 get_post를 부르도록 본문·댓글은 넣지 않습니다."""
    summary = post.summary or ""
    return {
        "id": post.id,
        "title": post.title,
        "summary": summary if len(summary) <= SUMMARY_PREVIEW else summary[:SUMMARY_PREVIEW] + "…",
        "coins": [c.symbol for c in post.coins],
        "tags": [t.name for t in post.tags],
        "sentiment": post.sentiment if post.sentiment_status in CLASSIFIED else "unclassified",
        "author": post.author,
        "comment_count": len(post.comments),
        "created_at": post.created_at.isoformat(timespec="minutes"),
    }


def search_posts(query=None, coin=None, tag=None, sentiment=None, date_from=None, date_to=None, limit=10) -> dict:
    words = (query or "").split()
    if len(words) > 5:
        raise ToolFailure("invalid_input", "query는 단어 5개까지 넣을 수 있습니다. 핵심 단어만 남겨 주세요.")
    symbol = v.coin_symbol(coin)
    period = v.date_range(date_from, date_to)          # 기간을 안 주면 전체 기간

    stmt = select(Post).order_by(Post.created_at.desc()).limit(limit)
    for w in words:                                     # 단어마다 제목·요약·본문 중 한 곳에는 있어야 함 (AND)
        like = f"%{w}%"
        stmt = stmt.where(or_(Post.title.ilike(like), Post.summary.ilike(like), Post.body.ilike(like)))
    if symbol:
        stmt = stmt.where(Post.coins.any(PostCoin.symbol == symbol))
    if tag and tag.strip():
        stmt = stmt.where(Post.tags.any(func.lower(Tag.name) == tag.strip().lstrip("#").lower()))
    if sentiment:                                       # 감성 필터는 확정된 글만
        stmt = stmt.where(Post.sentiment == sentiment, Post.sentiment_status.in_(CLASSIFIED))
    if period:
        stmt = stmt.where(Post.created_at >= period[0], Post.created_at < period[1])

    with SessionLocal() as s:
        posts = [_preview(p) for p in s.scalars(stmt)]
    return {
        "count": len(posts),
        "filters": {"query": query or None, "coin": symbol, "tag": tag or None, "sentiment": sentiment,
                    "date_from": period[0].date().isoformat() if period else None,
                    "date_to": (period[1] - timedelta(days=1)).date().isoformat() if period else None},
        "posts": posts,
    }


def get_post(post_id: int, max_comments: int = 30) -> dict:
    with SessionLocal() as s:
        post = s.get(Post, post_id)
        if post is None:
            raise ToolFailure("not_found", f"{post_id}번 게시글이 없습니다. search_posts로 ID를 먼저 확인하세요.")
        data = post_to_dict(post, with_comments=False)
        comments = [comment_to_dict(c) for c in post.comments]
    body = data["body"] or ""
    data["body_truncated"] = len(body) > BODY_MAX
    data["body"] = body[:BODY_MAX]
    data["comments"] = comments[-max_comments:]          # 너무 많으면 최근 댓글만
    data["comments_omitted"] = max(0, len(comments) - max_comments)
    if data["sentiment_status"] not in CLASSIFIED:
        data["sentiment"] = "unclassified"
    return data


def get_sentiment_stats(date_from=None, date_to=None, coin=None, top_n=5) -> dict:
    symbol = v.coin_symbol(coin)
    start, end = v.date_range(date_from, date_to, required=True)   # 기간 없으면 최근 7일

    stmt = select(Post).where(Post.created_at >= start, Post.created_at < end)
    if symbol:
        stmt = stmt.where(Post.coins.any(PostCoin.symbol == symbol))
    with SessionLocal() as s:
        posts = list(s.scalars(stmt))
        # 감성은 SQLite 기준으로 셉니다. Chroma 메타데이터의 감성은 색인 시점 값이라 늦을 수 있음.
        classified = [p for p in posts if p.sentiment_status in CLASSIFIED]
        counts = Counter(p.sentiment for p in classified)
        coins = Counter(c.symbol for p in posts for c in p.coins)
        tags = Counter(t.name for p in posts for t in p.tags)

    n = len(classified)
    return {
        "period": {"date_from": start.date().isoformat(), "date_to": (end - timedelta(days=1)).date().isoformat()},
        "coin": symbol,
        "total_posts": len(posts),
        "classified_posts": n,
        "unclassified_posts": len(posts) - n,        # 분류 대기(pending)·실패(failed). 비율 계산에서 뺌
        "counts": {k: counts.get(k, 0) for k in ("bullish", "bearish", "neutral")},
        "ratio_pct": {k: (round(counts.get(k, 0) * 100 / n, 1) if n else None) for k in ("bullish", "bearish", "neutral")},
        "top_coins": [{"symbol": k, "count": c} for k, c in coins.most_common(top_n)],
        "top_tags": [{"tag": k, "count": c} for k, c in tags.most_common(top_n)],
    }


# ---------- MCP 등록: 여기 타입 힌트와 docstring이 LLM이 보는 스키마·설명이 됩니다 ----------

Sentiment = Literal["bullish", "bearish", "neutral"]


def register(server, deps, read_only) -> None:
    @server.tool(name="search_posts", annotations=read_only)
    def _search_posts(
        query: Opt("제목·요약·본문에서 찾을 키워드. 공백으로 나눈 단어가 모두 들어간 글만", max_length=100) = None,
        coin: Coin = None,
        tag: Opt("태그 하나. 예: ETF, 규제", max_length=30) = None,
        sentiment: Annotated[Sentiment | None, Field(description="bullish=호재, bearish=악재, neutral=중립")] = None,
        date_from: Day = None,
        date_to: Day = None,
        limit: Annotated[int, Field(ge=1, le=20, description="최대 개수")] = 10,
    ) -> dict:
        """게시판 글을 키워드·코인·태그·감성·기간으로 찾습니다 (정확히 일치하는 조건 검색, 최신순).
        결과에는 요약만 있으니 본문과 댓글은 get_post로 보세요.
        의미가 비슷한 글(표현이 달라도 같은 내용)을 찾을 때는 detect_duplicate를 쓰세요.
        쓰지 마세요: 뉴스 내용을 설명하는 질문(ask_board가 근거와 함께 답함), 현재 시세(get_price)."""
        return search_posts(query, coin, tag, sentiment, date_from, date_to, limit)

    @server.tool(name="get_post", annotations=read_only)
    def _get_post(
        post_id: Annotated[int, Field(ge=1, description="게시글 ID")],
        max_comments: Annotated[int, Field(ge=0, le=100, description="가져올 최근 댓글 수")] = 30,
    ) -> dict:
        """게시글 하나의 본문, 태그, 코인, 감성(호재/악재)과 그 이유, 댓글 목록을 가져옵니다.
        댓글 요약, 논쟁 확인, 중복 글 비교처럼 글 내용을 자세히 봐야 할 때 쓰세요.
        쓰지 마세요: 글 ID를 모를 때(먼저 search_posts나 detect_duplicate로 ID 확인). ID를 지어내지 마세요."""
        return get_post(post_id, max_comments)

    @server.tool(name="get_sentiment_stats", annotations=read_only)
    def _get_sentiment_stats(
        date_from: Day = None,
        date_to: Day = None,
        coin: Coin = None,
        top_n: Annotated[int, Field(ge=1, le=10, description="많이 나온 코인·태그를 몇 개까지")] = 5,
    ) -> dict:
        """기간 동안 올라온 글의 호재/악재/중립 개수와 비율, 많이 나온 코인과 태그를 집계합니다.
        기간을 안 주면 오늘 포함 최근 7일, 최대 31일. 주간 리포트나 "요즘 분위기" 질문에 쓰세요.
        아직 분류되지 않은 글은 비율에서 빠지고 unclassified_posts로 따로 셉니다.
        쓰지 마세요: 글 하나의 호재/악재(get_post), 가격 변동(get_price)."""
        return get_sentiment_stats(date_from, date_to, coin, top_n)
