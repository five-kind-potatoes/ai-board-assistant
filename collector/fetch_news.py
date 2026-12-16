"""RSS를 받아서 NewsItem 목록으로 바꿉니다 (아직 DB에 넣지 않음).

흐름:  requests로 XML 받기 → feedparser로 파싱 → 항목마다 normalize.py로 다듬기
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import feedparser
import requests

from collector import normalize as nz
from collector.sources import Feed
from rag.aliases import find_coins

logger = logging.getLogger(__name__)

USER_AGENT = "coin-feed-assistant/0.1 (learning project; RSS reader)"
TIMEOUT_SEC = 15


class FeedError(Exception):
    """피드 하나를 받거나 읽지 못했을 때. 수집 전체를 멈추지 않고 그 피드만 건너뜁니다."""


@dataclass
class NewsItem:
    """DB에 넣기 직전의 기사 한 건. 필드 이름은 Post 모델(db/models.py)에 맞췄습니다."""
    title: str
    summary: str
    source: str
    source_url: str          # canonical_url 적용된 값 = 중복 제거 키
    created_at: datetime     # KST naive
    original_lang: str
    coins: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


def download(feed: Feed) -> bytes:
    """피드 XML을 받습니다. 타임아웃과 HTTP 오류를 FeedError 하나로 모읍니다."""
    try:
        res = requests.get(feed.url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_SEC)
        res.raise_for_status()
    except requests.RequestException as e:
        raise FeedError(f"{feed.name}: 다운로드 실패 ({e.__class__.__name__}: {e})") from e
    return res.content


def parse_feed(feed: Feed, xml: bytes, now: datetime, max_age: timedelta) -> list[NewsItem]:
    """XML → NewsItem 목록. 링크/제목이 없거나 너무 오래된 항목은 버립니다."""
    parsed = feedparser.parse(xml)
    if parsed.bozo and not parsed.entries:
        # bozo = feedparser가 "XML이 깨졌다"고 표시한 것. 항목이 하나라도 있으면 그대로 씁니다.
        raise FeedError(f"{feed.name}: RSS 파싱 실패 ({parsed.get('bozo_exception')})")

    items: list[NewsItem] = []
    for entry in parsed.entries:
        link, title = entry.get("link"), entry.get("title")
        if not link or not title:
            continue
        url = nz.canonical_url(link)
        if len(url) > nz.URL_MAX:
            continue
        created = nz.to_kst_naive(entry.get("published_parsed") or entry.get("updated_parsed"), now)
        if now - created > max_age:
            continue  # 첫 실행 때 몇 주 전 기사까지 쌓이지 않게

        title = nz.clip_title(title)
        excerpt = nz.make_excerpt(entry.get("summary"))   # summary = RSS <description>
        items.append(NewsItem(
            title=title,
            summary=excerpt or title,                       # 요약이 없는 피드도 있어서 제목으로 대신
            source=feed.name,
            source_url=url,
            created_at=created,
            original_lang=feed.lang,
            coins=find_coins(f"{title} {excerpt}")[:5],     # RAG에서 쓰는 별칭 표를 그대로 재사용
            tags=nz.clean_tags([t.get("term", "") for t in entry.get("tags", [])]),
        ))
    return items


def fetch_feed(feed: Feed, now: datetime, max_age: timedelta) -> list[NewsItem]:
    return parse_feed(feed, download(feed), now, max_age)
