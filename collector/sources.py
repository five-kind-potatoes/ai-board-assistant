"""수집 대상 RSS 목록.

고른 기준 (2026-12 확인):
- 키 없이 쓸 수 있는 공개 RSS
- 약관에서 자동 수집·AI 활용을 명시적으로 금지한 곳은 뺍니다 (예: Cointelegraph).
- 저장하는 것은 제목, RSS 요약(발췌), 원문 링크뿐입니다. 본문 전문은 저장하지 않습니다 (AGENTS.md 규칙).

소스를 바꾸고 싶으면 이 목록만 고치면 됩니다. 피드 하나가 실패해도 나머지는 계속 수집합니다.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Feed:
    name: str   # 화면의 "원문: ○○"와 DB posts.source에 들어가는 이름 (100자 이하)
    url: str
    lang: str = "en"


FEEDS: list[Feed] = [
    Feed("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml"),
    Feed("Decrypt", "https://decrypt.co/feed"),
    Feed("CryptoSlate", "https://cryptoslate.com/feed/"),
]
