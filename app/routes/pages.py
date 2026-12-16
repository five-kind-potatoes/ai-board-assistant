"""HTML 화면 라우트 (과제 5. 필수 화면)."""
from flask import Blueprint, abort, jsonify, render_template, request

from app.view_helpers import korean_date, mentioned_coins, sentiment_summary
from app.feed import SORTS, TABS, feed_page, newer_than, normalize, top_key
from app.market import MARKET_COINS
from db import repository as repo

bp = Blueprint("pages", __name__)


@bp.app_template_filter("hhmm")
def hhmm_filter(iso):
    return iso[11:16]


@bp.app_template_filter("kdate")
def kdate_filter(iso):
    return korean_date(iso)


@bp.app_template_filter("krw")
def krw_filter(value):
    return f"{value:,.0f}"


def _all_posts():
    return [repo.post_to_dict(p, with_comments=False) for p in repo.list_posts()]


@bp.get("/")
def index():
    """홈 피드 (뉴스룸). 조건(?tab, ?coin, ?sort)에 맞는 최신 20개만 그리고, 나머지는 "더보기"로 받습니다."""
    tab, coin, sort = normalize(request.args.get("tab"), request.args.get("coin"), request.args.get("sort"))
    posts = _all_posts()
    items, next_cursor = feed_page(posts, tab=tab, coin=coin, sort=sort)
    featured = [p for p in posts if p["must_see"]][:3] or posts[:3]
    return render_template(
        "index.html",
        items=items,
        next_cursor=next_cursor,
        top=top_key(items),
        tab=tab, coin=coin, sort=sort, tabs=TABS, sorts=SORTS,
        featured=featured,
        coins=mentioned_coins(posts),
        sentiment=sentiment_summary(posts),       # 호재/악재 막대는 조건과 상관없이 전체 글 기준
    )


@bp.get("/feed/more")
def feed_more():
    """더보기: 다음 20개를 HTML 조각으로 돌려줍니다. 다음 커서는 응답 헤더 X-Next-Cursor (없으면 빈 값)."""
    tab, coin, sort = normalize(request.args.get("tab"), request.args.get("coin"), request.args.get("sort"))
    items, next_cursor = feed_page(_all_posts(), tab=tab, coin=coin, sort=sort,
                                   cursor=request.args.get("cursor"))
    html = render_template("_feed_items.html", items=items)
    return html, 200, {"X-Next-Cursor": next_cursor or ""}


@bp.get("/feed/new_count")
def feed_new_count():
    """새 소식 알림: 화면 맨 위 글(after)보다 새로 들어온 글 수. 홈 화면이 60초마다 부릅니다."""
    tab, coin, _ = normalize(request.args.get("tab"), request.args.get("coin"), None)
    return jsonify(count=len(newer_than(_all_posts(), request.args.get("after", ""), tab=tab, coin=coin)))


@bp.get("/feed/new")
def feed_new():
    """새 소식 N개 보기: 새 글들을 HTML 조각으로. 새 맨 위 글 키는 응답 헤더 X-Top-Key."""
    tab, coin, _ = normalize(request.args.get("tab"), request.args.get("coin"), None)
    items = newer_than(_all_posts(), request.args.get("after", ""), tab=tab, coin=coin)
    html = render_template("_feed_items.html", items=items)
    return html, 200, {"X-Top-Key": top_key(items) or request.args.get("after", "")}


@bp.get("/market")
def market():
    """마켓 탭: 위쪽 시세표(우리 API가 업비트에서 받아옴) + 아래쪽 TradingView 차트 위젯.

    시세 숫자는 static/js/market.js가 /api/market/tickers를 5초마다 불러 채웁니다.
    서버는 코인 목록만 넘겨서, 업비트가 느려도 화면 뼈대는 바로 뜨게 합니다.
    """
    return render_template("market.html", coins=MARKET_COINS)


@bp.get("/posts/new")
def post_new():
    """게시글 작성 화면."""
    return render_template("post_new.html")


@bp.get("/posts/<int:post_id>")
def post_detail(post_id: int):
    """게시글 상세 화면."""
    post = repo.get_post(post_id)
    if post is None:
        abort(404)
    post = repo.post_to_dict(post)
    sort = request.args.get("sort", "latest")
    comments = sorted(post["comments"], key=lambda c: c["created_at"], reverse=(sort != "oldest"))
    return render_template("post_detail.html", post=post, comments=comments, sort=sort)
