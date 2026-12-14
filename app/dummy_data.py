"""홈 화면용 더미 데이터(키워드, 관심 코인)와 화면 헬퍼.

게시글은 DB(db/)에 있고, 수집기(collector/)가 실제 뉴스로 채웁니다.
마켓 시세는 더미를 지우고 마켓 탭(app/market.py, 업비트 실시세)으로 옮겼습니다.
헬퍼 함수는 db.repository.post_to_dict()가 만든 dict를 받습니다.
"""
from collections import Counter
from datetime import datetime

# 키워드로 보는 이슈 (롤링 바)
DUMMY_KEYWORDS = [
    {"keyword": "ETF 자금 유입", "headline": "비트코인·이더리움 현물 ETF 동반 순유입", "post_id": 1},
    {"keyword": "거래소 보안", "headline": "해외 거래소 해킹 의혹, 일부 출금 중단", "post_id": 3},
    {"keyword": "금리", "headline": "연준 위원 \"인하 서두를 필요 없다\"", "post_id": 5},
]

# 관심 코인 (로그인 기능이 없으므로 고정 더미)
DUMMY_WATCHLIST = ["BTC", "ETH"]

SENTIMENT_LABELS = {"bullish": "호재", "bearish": "악재", "neutral": "중립"}
_WEEKDAYS = "월화수목금토일"


def sentiment_summary(posts):
    """호재/악재/중립 개수와 비율. 나중에는 MCP tool get_sentiment_stats가 같은 계산을 합니다.

    분류가 끝난 글(llm, user)만 셉니다. pending(분류 전)·failed 글은 sentiment가 임시 neutral이라
    세면 중립이 부풀려집니다. 대신 classified / total로 "몇 건 중 몇 건 기준인지"를 화면에 보여줍니다.
    """
    counts = {key: 0 for key in SENTIMENT_LABELS}
    for post in posts:
        if post.get("sentiment_status", "user") in ("llm", "user"):
            counts[post["sentiment"]] += 1
    classified = sum(counts.values())
    return {
        "counts": counts,
        "ratio": {key: round(value * 100 / (classified or 1)) for key, value in counts.items()},
        "classified": classified,
        "total": len(posts),
    }


def group_by_date(posts, today="2026-12-11"):
    """최신순 게시글을 날짜별로 묶습니다. [(라벨, [게시글...]), ...]"""
    groups = {}
    for post in sorted(posts, key=lambda p: p["created_at"], reverse=True):
        day = post["created_at"][:10]
        groups.setdefault(day, []).append(post)
    result = []
    for day, items in groups.items():
        d = datetime.fromisoformat(day)
        label = f"{d.year}년 {d.month}월 {d.day}일 {_WEEKDAYS[d.weekday()]}요일"
        if day == today:
            label = "오늘, " + label
        result.append((label, items))
    return result


def popular_posts(posts, limit=4):
    """반응(호재+악재)과 댓글 수가 많은 순."""
    def score(p):
        return p["reactions"]["bullish"] + p["reactions"]["bearish"] + p["comment_count"] * 10
    return sorted(posts, key=score, reverse=True)[:limit]


def mentioned_coins(posts):
    """게시글에 많이 언급된 코인 순서."""
    return [coin for coin, _ in Counter(c for p in posts for c in p["coins"]).most_common()]

