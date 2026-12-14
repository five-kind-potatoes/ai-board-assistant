"""테스트 전용 고정 데이터(fixture) 적재: tests/fixtures/posts.json → 테스트 DB.

실제 앱은 이 데이터를 쓰지 않습니다. 게시글은 수집기(python -m collector.run)가 채웁니다.
이 33개 글은 내용이 고정돼 있어야 하는 테스트(필터, 상세 화면, RAG 검색 구조 등)를 위해서만 남겨 둡니다.
"""
import json
from datetime import datetime
from pathlib import Path

from db.models import Comment, Post, PostCoin
from db.repository import _get_or_create_tags
from db.session import SessionLocal

FIXTURE_FILE = Path(__file__).resolve().parent / "posts.json"


def load_fixture_posts(path: Path = FIXTURE_FILE) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["posts"]


def insert_fixture_posts(path: Path = FIXTURE_FILE) -> int:
    """fixture 게시글을 넣고 넣은 개수를 돌려줍니다."""
    items = load_fixture_posts(path)
    with SessionLocal() as s:
        for item in items:
            is_collected = item["author"] == "collector"
            s.add(Post(
                title=item["title"],
                summary=item["summary"],
                body=item.get("body") or item["summary"],
                author=item["author"],
                sentiment=item["sentiment"],
                # fixture 글은 감성이 이미 정해져 있으므로 "분류 끝난 글"로 넣습니다 (수집 글=llm, 사용자 글=user)
                sentiment_status="llm" if is_collected else "user",
                reaction_bullish=item["reactions"][0],
                reaction_bearish=item["reactions"][1],
                is_ai_summary=is_collected,
                is_featured=item.get("featured", False),
                source=item.get("source"),
                source_url=item.get("source_url"),
                original_lang=item.get("original_lang", "en" if is_collected else "ko"),
                created_at=datetime.fromisoformat(item["created_at"]),
                tags=_get_or_create_tags(s, item["tags"]),
                coins=[PostCoin(symbol=c) for c in item["coins"]],
                comments=[
                    Comment(author=c["author"], body=c["body"], created_at=datetime.fromisoformat(c["created_at"]))
                    for c in item.get("comments", [])
                ],
            ))
            s.flush()
        s.commit()
    return len(items)
