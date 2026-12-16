"""수집 한 번 실행: RSS 수집 → SQLite 저장 → 호재/악재 분류 → Chroma 증분 색인.

실행 (Docker):
    docker compose exec web python -m collector.run                 수집 + 분류 + 색인 (Gemini)
    docker compose exec web python -m collector.run --no-index      색인 빼고 (임베딩 호출 0)
    docker compose exec web python -m collector.run --no-classify   분류 빼고 (LLM 호출 0, 새 글은 pending으로 남음)
    docker compose exec web python -m collector.run --fake          분류·색인 모두 가짜 (연습용, 키 불필요)

나중에 30분 주기 스케줄러는 이 파일의 run_once()를 부르기만 하면 됩니다.
"""
import argparse
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from collector.fetch_news import FeedError, fetch_feed
from collector.sources import FEEDS, Feed
from collector.store import save_items

logger = logging.getLogger("collector")

LOG_FILE = Path(__file__).resolve().parent.parent / "logs" / "collector.log"


def max_age() -> timedelta:
    """이보다 오래된 기사는 넣지 않습니다. 첫 실행 때 너무 옛날 기사까지 쌓이는 걸 막습니다."""
    return timedelta(hours=int(os.getenv("COLLECT_MAX_AGE_HOURS", "168")))


@dataclass
class RunReport:
    fetched: int = 0
    inserted: int = 0
    duplicates: int = 0
    feed_errors: list[str] = field(default_factory=list)
    sentiment_summary: str = "건너뜀"
    index_summary: str = "건너뜀"
    index_failed: bool = False

    def summary(self) -> str:
        return (f"수집 {self.fetched}건 → 새 글 {self.inserted}, 중복 {self.duplicates}, "
                f"피드 실패 {len(self.feed_errors)} | 감성: {self.sentiment_summary} | 색인: {self.index_summary}")


def collect(feeds: list[Feed], fetch=None) -> RunReport:
    """모든 피드를 돌며 기사를 모아 저장합니다. 피드 하나가 실패해도 나머지는 계속합니다."""
    from db.repository import now_kst

    fetch = fetch or fetch_feed            # 테스트에서 네트워크 대신 가짜 함수를 넣을 수 있게
    report = RunReport()
    now, age = now_kst(), max_age()
    items = []
    for feed in feeds:
        try:
            got = fetch(feed, now, age)
            logger.info("%s: %d건", feed.name, len(got))
            items.extend(got)
        except FeedError as e:
            logger.warning("%s", e)
            report.feed_errors.append(str(e))
    report.fetched = len(items)
    saved = save_items(items)
    report.inserted, report.duplicates = saved.inserted, saved.duplicates
    return report


def run_once(index: bool = True, fake: bool = False, feeds: list[Feed] | None = None,
             classify: bool = True, sentiment_llm=None) -> RunReport:
    """수집 1회. 분류나 색인이 실패해도 저장한 글은 그대로 둡니다.

    - 분류 실패: 글이 pending으로 남고 다음 회차에 다시 분류 (sentiment/classify.py)
    - 색인 실패: 다음 실행 때 해시 비교로 따라잡음
    순서: 분류를 색인보다 먼저 합니다. 색인 메타데이터에 sentiment가 들어가므로 분류된 값이 들어가는 게 낫습니다.
    (단, 이미 색인된 글은 내용 해시가 같으면 다시 넣지 않으므로 Chroma 쪽 sentiment는 옛값일 수 있습니다.
     감성 통계는 Chroma가 아니라 DB에서 계산해야 합니다.)
    """
    report = collect(feeds or FEEDS)
    if classify:
        from sentiment.classify import run_classification
        # 이번에 새로 들어온 글 + 지난 회차에 못 한 글 (pending 전체에서 한 회차 분량만)
        report.sentiment_summary = run_classification(llm=sentiment_llm, fake=fake).summary()
    if index:
        from rag.embedding import EmbeddingError
        from rag.index import IndexMismatchError, run_index
        try:
            idx = run_index(fake=fake)
            report.index_summary = idx.summary().splitlines()[0]
            report.index_failed = bool(idx.failed)
        except (EmbeddingError, IndexMismatchError) as e:
            report.index_summary = f"실패 ({e})"
            report.index_failed = True
    logger.info(report.summary())
    return report


def setup_logging() -> None:
    """화면과 logs/collector.log 양쪽에 남깁니다 (30분 주기로 돌 때 기록을 보려고)."""
    LOG_FILE.parent.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for handler in (logging.StreamHandler(), logging.FileHandler(LOG_FILE, encoding="utf-8")):
        handler.setFormatter(fmt)
        root.addHandler(handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="코인 뉴스 RSS를 수집해 DB에 저장하고 Chroma에 색인합니다.")
    parser.add_argument("--no-index", action="store_true", help="수집만 하고 색인은 하지 않음")
    parser.add_argument("--no-classify", action="store_true", help="호재/악재 분류를 하지 않음 (LLM 호출 0)")
    parser.add_argument("--fake", action="store_true", help="분류·색인을 가짜로 (API 키 불필요)")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv()                      # 도커 밖에서 실행할 때 .env를 읽음
    except ImportError:
        pass
    setup_logging()

    from app import create_app
    create_app()                           # DB 연결 + 테이블 생성

    report = run_once(index=not args.no_index, fake=args.fake, classify=not args.no_classify)
    print(report.summary())
    all_feeds_failed = len(report.feed_errors) == len(FEEDS)
    return 1 if all_feeds_failed or report.index_failed else 0


if __name__ == "__main__":
    sys.exit(main())
