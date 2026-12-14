"""NewsItem을 posts 테이블에 저장합니다. source_url이 이미 있으면 건너뜁니다 (중복 제거)."""
from dataclasses import dataclass

from sqlalchemy import select

from collector.fetch_news import NewsItem
from db.models import Post, PostCoin
from db.repository import _get_or_create_tags
from db.session import SessionLocal

COLLECTOR_AUTHOR = "collector"


@dataclass
class SaveReport:
    inserted: int = 0
    duplicates: int = 0


def save_items(items: list[NewsItem]) -> SaveReport:
    """새 기사만 넣고, 넣은 개수와 중복 개수를 돌려줍니다.

    중복 판단은 두 겹입니다.
    1) DB에 이미 있는 source_url (이전 실행에서 넣은 기사)
    2) 이번 실행 안에서 같은 URL (여러 피드에 같은 기사가 실린 경우)
    마지막 안전장치로 source_url 컬럼에 unique 제약이 있습니다 (db/models.py).
    """
    report = SaveReport()
    if not items:
        return report
    urls = [i.source_url for i in items]
    with SessionLocal() as s:
        existing = set(s.scalars(select(Post.source_url).where(Post.source_url.in_(urls))))
        for item in sorted(items, key=lambda i: i.created_at):   # 오래된 것부터 → id 순서 = 시간 순서
            if item.source_url in existing:
                report.duplicates += 1
                continue
            existing.add(item.source_url)
            s.add(Post(
                title=item.title,
                summary=item.summary,
                body=item.summary,          # 전문은 저장하지 않으므로 본문 = 발췌문
                author=COLLECTOR_AUTHOR,
                sentiment="neutral",        # 임시값. 저장 직후 sentiment/ 단계가 LLM으로 분류함
                sentiment_status="pending",  # "아직 분류 전" 표시. 진짜 중립(llm + neutral)과 구분됨
                is_ai_summary=False,        # 아직 번역 전. sentiment/가 번역하면 True ("AI 번역" 표시)
                source=item.source,
                source_url=item.source_url,
                original_lang=item.original_lang,
                title_original=item.title,      # 번역 후에도 원문을 남겨 둠 (title은 한국어로 바뀜)
                summary_original=item.summary,
                created_at=item.created_at,
                tags=_get_or_create_tags(s, item.tags),
                coins=[PostCoin(symbol=c) for c in item.coins],
            ))
            s.flush()  # 새 태그를 다음 기사에서 다시 찾을 수 있게 반영
            report.inserted += 1
        s.commit()
    return report
