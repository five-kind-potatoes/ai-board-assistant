"""홈 화면 헬퍼 (호재/악재 비율, 인기 점수, 날짜 표시).

게시글은 DB(db/)에 있고, 수집기(collector/)가 실제 뉴스로 채웁니다.
마켓 시세는 더미를 지우고 마켓 탭(app/market.py, 업비트 실시세)으로 옮겼습니다.
헬퍼 함수는 db.repository.post_to_dict()가 만든 dict를 받습니다.
"""
from collections import Counter
from datetime import datetime

SENTIMENT_LABELS = {"bullish": "호재", "bearish": "악재", "neutral": "중립"}
_WEEKDAYS = "월화수목금토일"


def _percentages(counts):
    """개수를 정수 %로 바꾸되 합이 정확히 100이 되게 합니다 (최대 나머지 방식).

    각각 반올림하면 33.4/33.3/33.3 → 33/33/33 처럼 합이 99나 101이 될 수 있어서,
    먼저 내림한 뒤 남은 %를 소수점 이하가 큰 항목부터 1씩 나눠 줍니다. 분류된 글이 없으면 모두 0.
    """
    total = sum(counts.values())
    if not total:
        return {key: 0 for key in counts}
    exact = {key: value * 100 / total for key, value in counts.items()}
    result = {key: int(v) for key, v in exact.items()}
    for key in sorted(exact, key=lambda k: exact[k] - result[k], reverse=True)[:100 - sum(result.values())]:
        result[key] += 1
    return result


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
        "ratio": _percentages(counts),
        "classified": classified,
        "total": len(posts),
    }


def popular_score(p):
    """많이 본 순 점수: 반응(호재+악재) + 댓글 x10. (조회수는 따로 세지 않습니다)"""
    return p["reactions"]["bullish"] + p["reactions"]["bearish"] + p["comment_count"] * 10


def popular_posts(posts, limit=4):
    """반응(호재+악재)과 댓글 수가 많은 순."""
    return sorted(posts, key=popular_score, reverse=True)[:limit]


def korean_date(iso):
    """'2026-12-16T10:05:00' -> '2026년 12월 16일 수요일'"""
    d = datetime.fromisoformat(iso[:10])
    return f"{d.year}년 {d.month}월 {d.day}일 {_WEEKDAYS[d.weekday()]}요일"


def mentioned_coins(posts):
    """게시글에 많이 언급된 코인 순서."""
    return [coin for coin, _ in Counter(c for p in posts for c in p["coins"]).most_common()]

