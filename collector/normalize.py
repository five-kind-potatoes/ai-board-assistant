"""RSS 항목 하나를 게시글(Post)에 넣을 값으로 다듬는 순수 함수들.

네트워크도 DB도 쓰지 않아서 테스트하기 쉽습니다 (tests/test_collector.py).
"""
import html
import re
import time
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from db.repository import KST

EXCERPT_MAX = 300   # 피드에 보일 발췌 길이. 전문 저장을 피하려고 짧게 자릅니다.
TITLE_MAX = 200     # posts.title 컬럼 길이 (db/models.py)
URL_MAX = 500       # posts.source_url 컬럼 길이
TAG_MAX_LEN = 20    # db/repository.py LIMITS["tag"]
TAG_MAX_COUNT = 3

# 같은 기사인데 추적용 파라미터만 다른 링크를 하나로 보려고 지우는 쿼리 키
_TRACKING_KEYS = {"ref", "source", "outputtype", "fbclid", "gclid", "mc_cid", "mc_eid"}

# WordPress 피드가 요약 끝에 붙이는 문구: "The post 제목 appeared first on 사이트."
_WP_FOOTER = re.compile(r"\s*The post .{0,300}? appeared first on .{0,100}?\.?\s*$", re.S)


def canonical_url(url: str) -> str:
    """중복 제거 키로 쓸 URL. 같은 기사면 같은 문자열이 나오게 만듭니다.

    - scheme/host 소문자, #조각 제거
    - utm_* 같은 추적 파라미터 제거 (나머지 쿼리는 순서를 정렬해서 유지)
    - 경로 끝의 / 제거 ("/a/" 와 "/a" 를 같게)
    """
    parts = urlsplit(url.strip())
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_KEYS
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(sorted(query)), ""))


def strip_html(text: str | None) -> str:
    """HTML 태그를 지우고 &amp; 같은 엔티티를 글자로 바꾼 뒤 공백을 한 칸으로 모읍니다."""
    if not text:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def make_excerpt(raw_summary: str | None, limit: int = EXCERPT_MAX) -> str:
    """RSS 요약(description)에서 발췌문을 만듭니다.

    본문 전문(content:encoded)은 일부러 쓰지 않습니다. 길면 문장 끝(. ! ?)에서,
    없으면 단어 경계에서 자르고 "…"를 붙입니다.
    """
    text = _WP_FOOTER.sub("", strip_html(raw_summary)).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if end >= limit // 2:
        return cut[: end + 1]
    space = cut.rfind(" ")
    return (cut[:space] if space > 0 else cut).rstrip(",;: ") + "…"


def to_kst_naive(struct: time.struct_time | None, fallback: datetime) -> datetime:
    """feedparser가 준 발행 시각(UTC struct_time)을 KST naive datetime으로 바꿉니다.

    이 프로젝트는 시간을 "한국 시간, 시간대 정보 없음"으로 저장합니다 (db/repository.py now_kst).
    발행 시각이 없거나 미래(시계 오차)면 수집 시각(fallback)을 씁니다.
    """
    if not struct:
        return fallback
    dt = datetime(*struct[:6], tzinfo=timezone.utc).astimezone(KST).replace(tzinfo=None)
    return min(dt, fallback)


def clean_tags(terms: list[str]) -> list[str]:
    """RSS 카테고리 → 태그. 너무 긴 것과 중복은 빼고 앞에서 3개만."""
    tags: list[str] = []
    for term in terms:
        tag = re.sub(r"\s+", " ", strip_html(term)).strip().lstrip("#")
        if tag and len(tag) <= TAG_MAX_LEN and tag.lower() not in (t.lower() for t in tags):
            tags.append(tag)
        if len(tags) == TAG_MAX_COUNT:
            break
    return tags


def clip_title(title: str) -> str:
    title = strip_html(title)
    return title if len(title) <= TITLE_MAX else title[: TITLE_MAX - 1].rstrip() + "…"
