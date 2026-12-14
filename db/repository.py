"""게시글·댓글 저장소 함수. 라우트와 (나중에) MCP tool이 이 함수들을 씁니다.

입력값 검증도 여기서 합니다. 잘못된 입력은 ValidationError를 던지고,
API는 이를 400 응답으로 바꿉니다.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from db.models import Base, Comment, Post, PostCoin, Tag
from db.session import SessionLocal

KST = timezone(timedelta(hours=9))  # 화면과 저장 시간은 한국 시간 기준

SENTIMENTS = ("bullish", "bearish", "neutral")
REACTION_TYPES = ("bullish", "bearish")
LIMITS = {"title": 200, "body": 10_000, "author": 30, "comment": 1_000, "tag": 20, "tags": 5, "coins": 5}


class ValidationError(ValueError):
    """입력값이 잘못됐을 때. message는 사용자에게 그대로 보여도 되는 한국어 문장입니다."""


def now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None, microsecond=0)


# ---------- 직렬화 ----------

def post_to_dict(post: Post, with_comments: bool = True) -> dict:
    data = {
        "id": post.id,
        "title": post.title,
        "summary": post.summary,
        "body": post.body,
        "author": post.author,
        "tags": [t.name for t in post.tags],
        "coins": [c.symbol for c in post.coins],
        "sentiment": post.sentiment,
        "sentiment_status": post.sentiment_status,   # pending이면 sentiment는 아직 임시값(neutral)
        "sentiment_reason": post.sentiment_reason,
        "reactions": {"bullish": post.reaction_bullish, "bearish": post.reaction_bearish},
        "is_ai_summary": post.is_ai_summary,
        "must_see": post.is_featured,
        "source": post.source,
        "source_url": post.source_url,
        "original_lang": post.original_lang,
        "title_original": post.title_original,       # 번역된 수집 글의 원문 제목 (없으면 None)
        "comment_count": len(post.comments),
        "created_at": post.created_at.isoformat(timespec="seconds"),
    }
    if with_comments:
        data["comments"] = [comment_to_dict(c) for c in post.comments]
    return data


def comment_to_dict(comment: Comment) -> dict:
    return {
        "id": comment.id,
        "author": comment.author,
        "body": comment.body,
        "created_at": comment.created_at.isoformat(timespec="seconds"),
    }


# ---------- 검증 ----------

def _josa(word, with_batchim, without_batchim):
    """한국어 조사 고르기: _josa("제목", "을", "를") -> "제목을"."""
    code = ord(word[-1]) - 0xAC00
    has_batchim = 0 <= code <= 11171 and code % 28 != 0
    return word + (with_batchim if has_batchim else without_batchim)


def _text(value, field, label, max_len):
    if value is not None and not isinstance(value, str):
        raise ValidationError(f"{_josa(label, '은', '는')} 문자열이어야 합니다.")
    value = (value or "").strip()
    if not value:
        raise ValidationError(f"{_josa(label, '을', '를')} 입력하세요.")
    if len(value) > max_len:
        raise ValidationError(f"{_josa(label, '은', '는')} {max_len}자 이하로 입력하세요.")
    return value


def _string_list(value, label, max_items, max_len, upper=False):
    """리스트 또는 쉼표로 구분된 문자열을 받아 중복 없는 리스트로 만듭니다."""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValidationError(f"{_josa(label, '은', '는')} 문자열 목록이어야 합니다.")
    items = []
    for v in value:
        v = v.strip().lstrip("#")
        if upper:
            v = v.upper()
        if v and v not in items:
            items.append(v)
    if len(items) > max_items:
        raise ValidationError(f"{_josa(label, '은', '는')} {max_items}개까지 입력할 수 있습니다.")
    if any(len(v) > max_len for v in items):
        raise ValidationError(f"{_josa(label, '은', '는')} 각각 {max_len}자 이하로 입력하세요.")
    return items


def validate_post_input(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("JSON 객체로 보내주세요.")
    sentiment = data.get("sentiment") or "neutral"
    if sentiment not in SENTIMENTS:
        raise ValidationError("sentiment는 bullish, bearish, neutral 중 하나여야 합니다.")
    return {
        "title": _text(data.get("title"), "title", "제목", LIMITS["title"]),
        "body": _text(data.get("body"), "body", "본문", LIMITS["body"]),
        "author": _text(data.get("author"), "author", "작성자", LIMITS["author"]),
        "tags": _string_list(data.get("tags"), "태그", LIMITS["tags"], LIMITS["tag"]),
        "coins": _string_list(data.get("coins"), "코인", LIMITS["coins"], 10, upper=True),
        "sentiment": sentiment,
    }


# ---------- 조회 ----------

def list_posts(tag: str | None = None, coin: str | None = None, limit: int | None = None) -> list[Post]:
    with SessionLocal() as s:
        stmt = select(Post).order_by(Post.created_at.desc())
        if tag:
            stmt = stmt.where(Post.tags.any(Tag.name == tag))
        if coin:
            stmt = stmt.where(Post.coins.any(PostCoin.symbol == coin.upper()))
        if limit:
            stmt = stmt.limit(limit)
        return list(s.scalars(stmt))


def get_post(post_id: int) -> Post | None:
    with SessionLocal() as s:
        return s.get(Post, post_id)


def count_posts() -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count(Post.id)))


# ---------- 쓰기 ----------

def _get_or_create_tags(s, names):
    tags = []
    for name in names:
        tag = s.scalar(select(Tag).where(Tag.name == name))
        if tag is None:
            tag = Tag(name=name)
            s.add(tag)
        tags.append(tag)
    return tags


def create_post(data: dict) -> Post:
    """사용자 글 작성. data는 검증 전 원본(JSON)."""
    clean = validate_post_input(data)
    with SessionLocal() as s:
        post = Post(
            title=clean["title"],
            body=clean["body"],
            summary=clean["body"][:200],
            author=clean["author"],
            sentiment=clean["sentiment"],
            sentiment_status="user",          # 작성자가 고른 값. LLM 분류 대상이 아님
            original_lang="ko",
            created_at=now_kst(),
            tags=_get_or_create_tags(s, clean["tags"]),
            coins=[PostCoin(symbol=c) for c in clean["coins"]],
        )
        s.add(post)
        s.commit()
        post_id = post.id
    return get_post(post_id)  # 새 세션에서 태그·코인·댓글까지 다시 읽어 돌려줍니다


def add_comment(post_id: int, data: dict) -> Comment | None:
    if not isinstance(data, dict):
        raise ValidationError("JSON 객체로 보내주세요.")
    author = _text(data.get("author"), "author", "작성자", LIMITS["author"])
    body = _text(data.get("body"), "body", "댓글", LIMITS["comment"])
    with SessionLocal() as s:
        if s.get(Post, post_id) is None:
            return None
        comment = Comment(post_id=post_id, author=author, body=body, created_at=now_kst())
        s.add(comment)
        s.commit()
        return comment


def add_reaction(post_id: int, reaction_type) -> dict | None:
    """호재/악재 반응 +1. 지금은 한 사람이 여러 번 누를 수 있습니다 (docs/backlog.md 참고)."""
    if reaction_type not in REACTION_TYPES:
        raise ValidationError("반응은 bullish 또는 bearish만 가능합니다.")
    with SessionLocal() as s:
        post = s.get(Post, post_id)
        if post is None:
            return None
        column = Post.reaction_bullish if reaction_type == "bullish" else Post.reaction_bearish
        s.query(Post).filter(Post.id == post_id).update({column: column + 1})
        s.commit()
        s.refresh(post)
        return {"bullish": post.reaction_bullish, "bearish": post.reaction_bearish}


def create_all():
    from db.session import engine
    from db.upgrade import add_missing_columns
    Base.metadata.create_all(engine)
    add_missing_columns(engine)          # 예전 DB 파일에 새 컬럼(감성 상태 등)만 채워 넣음
