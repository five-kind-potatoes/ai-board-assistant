"""홈 피드 목록: 탭·코인·정렬 조건으로 거르고, 20개씩 끊어서 돌려줍니다 ("더보기").

처음 화면(GET /)과 더보기(GET /feed/more)가 같은 함수를 씁니다.

커서(cursor) 방식
- 최신순: 마지막으로 보여 준 글의 "작성시각_ID"를 커서로 씁니다. 다음 요청은 그 글보다 오래된 글부터 줍니다.
  page=2처럼 몇 번째인지로 자르면, 그 사이 수집기(30분마다)가 새 글을 넣었을 때 같은 글이 두 번 나오거나
  한 글이 빠집니다. "이 글보다 오래된 것"으로 자르면 새 글이 들어와도 밀리지 않습니다.
- 많이 본 순: 점수(반응+댓글)는 새 글이 들어와도 거의 안 바뀌므로 단순히 "몇 개 건너뛸지"(숫자)를 커서로 씁니다.

게시글 수가 수천 개 수준이라 지금은 전체를 읽어 파이썬에서 거릅니다. 많아지면 SQL 조건으로 옮기면 됩니다.
"""
from app.view_helpers import popular_score

PAGE_SIZE = 20

# 탭: 화면 이름과 조건. 키는 URL의 ?tab= 값입니다.
TABS = {
    "": "전체",
    "bullish": "호재",
    "bearish": "악재",
    "user": "사용자 글",
}
SORTS = {"latest": "최신 뉴스", "popular": "많이 본 뉴스"}


def _match(post: dict, tab: str, coin: str) -> bool:
    if tab in ("bullish", "bearish") and post["sentiment"] != tab:
        return False
    if tab == "user" and post["author"] == "collector":
        return False
    if coin and coin not in post["coins"]:
        return False
    return True


def _latest_key(post: dict) -> str:
    # "2026-12-16T10:05:00_000123": 문자열 비교만으로 (작성시각, ID) 순서가 맞도록 ID를 0으로 채웁니다
    return f"{post['created_at']}_{post['id']:09d}"


def top_key(items: list[dict]) -> str:
    """화면 맨 위 글의 키. "새 소식" 확인 때 이 키보다 새로운 글만 셉니다."""
    return _latest_key(items[0]) if items else ""


def newer_than(posts: list[dict], after: str, tab: str = "", coin: str = "", limit: int = 50) -> list[dict]:
    """after 키보다 새로운 글 (최신순, 같은 탭·코인 조건). 화면에 이미 있는 글은 나오지 않습니다.

    "새 소식 N개" 알림용입니다. after가 비어 있으면(목록이 비어 있던 경우) 조건에 맞는 글 전부가 새 글입니다.
    """
    items = [p for p in posts if _match(p, tab, coin) and _latest_key(p) > (after or "")]
    items.sort(key=_latest_key, reverse=True)
    return items[:limit]


def normalize(tab: str | None, coin: str | None, sort: str | None) -> tuple[str, str, str]:
    """URL에서 온 값을 허용된 값으로만 바꿉니다 (모르는 값은 기본값)."""
    tab = tab if tab in TABS else ""
    sort = sort if sort in SORTS else "latest"
    coin = (coin or "").strip().upper()[:10]
    return tab, coin, sort


def feed_page(posts: list[dict], tab: str = "", coin: str = "", sort: str = "latest",
              cursor: str | None = None, limit: int = PAGE_SIZE) -> tuple[list[dict], str | None]:
    """조건에 맞는 글 limit개와 다음 커서를 돌려줍니다. 더 없으면 다음 커서는 None."""
    items = [p for p in posts if _match(p, tab, coin)]

    if sort == "popular":
        items.sort(key=lambda p: (popular_score(p), _latest_key(p)), reverse=True)
        start = int(cursor) if cursor and cursor.isdigit() else 0
        page = items[start:start + limit]
        next_cursor = str(start + limit) if start + limit < len(items) else None
        return page, next_cursor

    items.sort(key=_latest_key, reverse=True)
    if cursor:
        items = [p for p in items if _latest_key(p) < cursor]   # 커서 글보다 오래된 글만
    page = items[:limit]
    next_cursor = _latest_key(page[-1]) if len(items) > limit else None
    return page, next_cursor
