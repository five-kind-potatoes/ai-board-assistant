"""수집 글을 LLM으로 가공해 DB에 저장합니다: 호재/악재/중립 분류 + 한국어 번역 (한 번 호출).

번역은 새로 수집된 글(pending)에만 합니다. 이미 분류가 끝난 예전 영어 글은 다시 부르지 않습니다 (호출 절약).
필요하면 `--translate-recent N`으로 최근 N건만 골라 다시 가공할 수 있습니다.

흐름 (한 회차):
  1. DB에서 sentiment_status='pending'인 수집 글을 최신순으로 최대 batch_size × max_calls건 꺼냄
  2. batch_size(기본 10)건씩 묶어 LLM 한 번 호출 → JSON 결과
  3. 결과를 코드가 검증 (id가 보낸 것과 맞는지, 라벨이 세 값 중 하나인지)
  4. 통과한 것만 저장 (status=llm). 빠지거나 틀린 글은 pending 그대로 + 실패 횟수 +1
  5. 실패 횟수가 MAX_ATTEMPTS에 닿으면 status=failed (같은 글에 호출을 계속 쓰지 않게)

실패 처리 원칙: 분류가 실패해도 수집·색인은 멈추지 않습니다. 글은 pending으로 남고 다음 회차(30분 뒤)에 다시 시도합니다.
  - 한도 초과(429)·일시 장애: 기다려도 이번 회차엔 안 될 가능성이 커서 회차를 멈춤. 글 탓이 아니므로 실패 횟수는 그대로.
  - 키 오류·잘못된 요청(400/401/403/404): 설정 문제라 회차를 멈춤. 실패 횟수 그대로.
  - 응답 형식 불량·빈 응답: 그 묶음의 글 탓일 수 있으므로 실패 횟수 +1, 다음 묶음은 계속.

실행:
  python -m sentiment.classify              대기 중(pending) 글을 한 회차 분량만 분류 (최대 50건)
  python -m sentiment.classify --backfill   대기 중 글이 없어질 때까지 (기존 글 한꺼번에 분류할 때)
  python -m sentiment.classify --fake       LLM 대신 키워드 규칙 가짜 분류기 (키 불필요, 연습용)
  python -m sentiment.classify --translate-recent 20   번역 안 된 예전 글 중 최근 20건만 다시 가공
"""
import argparse
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy import select, update

from sentiment.prompt import (LABELS, REASON_MAX, RESULT_SCHEMA, SUMMARY_KO_MAX, SYSTEM_PROMPT, TITLE_KO_MAX,
                              build_user_message)

_HANGUL = re.compile(r"[가-힣]")

logger = logging.getLogger("sentiment")

BATCH_SIZE = 10          # 한 번 호출에 넣는 기사 수. 호출 횟수(무료 한도)를 아끼려고 묶습니다.
MAX_CALLS_PER_RUN = 5    # 한 회차 최대 호출 수. 30분마다 돌면 하루 최대 240회지만, 실제로는 새 글만큼만 (보통 1~2회)
CALL_INTERVAL_SEC = 4.0  # 호출 사이 간격. 무료 한도 분당 15회 → 4초 간격이면 넘지 않음
MAX_ATTEMPTS = 3         # 같은 글이 이만큼 실패하면 failed로 멈춤
EXCERPT_MAX = 400        # LLM에 보내는 발췌문 길이 상한 (토큰 절약). 수집 발췌문은 보통 이보다 짧음

STOP_CODES = {400, 401, 403, 404}   # 다시 해도 같은 결과인 설정 오류


@dataclass
class Article:
    """LLM에 보내는 기사 한 건. DB의 Post에서 분류에 필요한 것만 꺼냅니다."""
    id: int
    title: str
    excerpt: str
    source: str
    coins: list[str]

    def to_prompt(self) -> dict:
        return {"id": self.id, "title": self.title, "excerpt": self.excerpt[:EXCERPT_MAX],
                "source": self.source, "coins": self.coins}


@dataclass
class Label:
    id: int
    label: str      # bullish / bearish / neutral
    reason: str
    title_ko: str = ""
    summary_ko: str = ""


class ResponseError(ValueError):
    """LLM 응답이 JSON이 아니거나 모양이 통째로 틀림 (묶음 전체 실패)."""


# ---------------------------------------------------------------------------
# 1. 응답 검증: LLM 출력은 믿지 않고 코드가 확인합니다
# ---------------------------------------------------------------------------

def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())                # 줄바꿈·연속 공백 정리
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_response(text: str, expected_ids: list[int]) -> tuple[dict[int, Label], list[str]]:
    """LLM 응답 JSON → {id: Label}, 문제 목록.

    한 건이 틀렸다고 묶음 전체를 버리지 않습니다. 맞는 건 받고, 틀린 건 문제 목록에 적고 버립니다.
    받지 못한 id(누락)는 호출한 쪽이 expected_ids와 비교해서 압니다.
    """
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError) as e:
        raise ResponseError(f"JSON이 아닙니다: {e}") from None
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ResponseError("results 목록이 없습니다.")

    expected = set(expected_ids)
    accepted: dict[int, Label] = {}
    problems: list[str] = []
    for item in data["results"]:
        if not isinstance(item, dict):
            problems.append(f"항목이 객체가 아님: {item!r:.60}")
            continue
        pid, label, reason = item.get("id"), item.get("label"), item.get("reason_ko")
        if isinstance(pid, bool) or not isinstance(pid, int) or pid not in expected:
            problems.append(f"보내지 않은 id: {pid!r:.20}")     # LLM이 지어낸 id → 다른 글을 덮어쓰지 않게 버림
            continue
        if pid in accepted:
            problems.append(f"id {pid} 중복")                   # 처음 것만 씀
            continue
        if label not in LABELS:
            problems.append(f"id {pid}: 잘못된 라벨 {label!r:.20}")
            continue
        reason = _clip(reason, REASON_MAX)
        title_ko = _clip(item.get("title_ko"), TITLE_KO_MAX)
        summary_ko = _clip(item.get("summary_ko"), SUMMARY_KO_MAX)
        if not reason:
            problems.append(f"id {pid}: 이유가 비어 있음")
            continue
        # 번역 확인: 비어 있거나 한글이 한 글자도 없으면 번역이 안 된 것 (영어를 그대로 돌려준 경우 등)
        if not _HANGUL.search(title_ko) or (summary_ko and not _HANGUL.search(summary_ko)):
            problems.append(f"id {pid}: 번역이 비었거나 한국어가 아님")
            continue
        accepted[pid] = Label(pid, label, reason, title_ko, summary_ko)
    return accepted, problems


def classify_batch(llm, articles: list[Article]) -> tuple[dict[int, Label], list[str]]:
    """기사 묶음 하나 → LLM 1회 호출 → 검증된 라벨. LLM 오류(LLMError)는 그대로 올려 보냅니다."""
    text = llm.generate(SYSTEM_PROMPT, build_user_message([a.to_prompt() for a in articles]))
    return parse_response(text, [a.id for a in articles])


# ---------------------------------------------------------------------------
# 2. DB 읽기/쓰기
# ---------------------------------------------------------------------------

def pending_articles(limit: int | None) -> list[Article]:
    """분류 대기 중인 수집 글. 최신 글부터 (홈 지표에 먼저 보이는 글을 먼저 분류)."""
    from db.models import Post
    from db.session import SessionLocal

    with SessionLocal() as s:
        stmt = select(Post).where(Post.sentiment_status == "pending").order_by(Post.created_at.desc())
        if limit:
            stmt = stmt.limit(limit)
        # LLM에는 항상 원문을 보냅니다 (다시 가공할 때 번역문을 또 번역하지 않게)
        return [Article(p.id, p.title_original or p.title, p.summary_original or p.summary or "",
                        p.source or "", [c.symbol for c in p.coins])
                for p in s.scalars(stmt)]


def save_labels(labels: dict[int, Label], model_id: str) -> int:
    """검증된 결과 저장. 여전히 pending인 글만 바꿉니다 (그사이 다른 실행이 바꿨으면 건드리지 않음).

    번역: 외국어 글이면 title/summary/body를 한국어로 바꾸고 is_ai_summary=True ("AI 번역" 표시).
          원문은 title_original/summary_original에 이미 들어 있습니다 (collector/store.py).
          RAG 색인은 내용이 바뀐 것을 해시로 알아채고 다음 색인 때 한국어로 다시 임베딩합니다.
    """
    from db.models import Post
    from db.repository import now_kst
    from db.session import SessionLocal

    now = now_kst()
    saved = 0
    with SessionLocal() as s:
        for lab in labels.values():
            post = s.get(Post, lab.id)
            if post is None or post.sentiment_status != "pending":
                continue
            post.sentiment, post.sentiment_status = lab.label, "llm"
            post.sentiment_reason, post.sentiment_model, post.sentiment_at = lab.reason, model_id, now
            if post.original_lang != "ko" and lab.title_ko:
                if post.title_original is None:          # 혹시 원문이 비어 있으면 덮어쓰기 전에 보관
                    post.title_original, post.summary_original = post.title, post.summary
                post.title = lab.title_ko
                post.summary = post.body = lab.summary_ko or post.summary
                post.is_ai_summary = True
            saved += 1
        s.commit()
    return saved


def record_failures(ids: list[int]) -> int:
    """실패 횟수 +1. MAX_ATTEMPTS에 닿은 글은 failed로 바꾸고, 그 개수를 돌려줍니다."""
    from db.models import Post
    from db.session import SessionLocal

    if not ids:
        return 0
    with SessionLocal() as s:
        s.execute(update(Post).where(Post.id.in_(ids), Post.sentiment_status == "pending")
                  .values(sentiment_attempts=Post.sentiment_attempts + 1))
        res = s.execute(update(Post)
                        .where(Post.id.in_(ids), Post.sentiment_status == "pending",
                               Post.sentiment_attempts >= MAX_ATTEMPTS)
                        .values(sentiment_status="failed"))
        s.commit()
        return res.rowcount


def requeue_untranslated(n: int) -> int:
    """번역 안 된 예전 수집 글 중 최근 n건을 다시 pending으로 (번역 기능 이전에 분류만 된 글용)."""
    from db.models import Post
    from db.session import SessionLocal

    with SessionLocal() as s:
        ids = list(s.scalars(select(Post.id)
                             .where(Post.author == "collector", Post.original_lang != "ko",
                                    Post.is_ai_summary.is_(False), Post.sentiment_status.in_(("llm", "failed")))
                             .order_by(Post.created_at.desc()).limit(n)))
        if ids:
            s.execute(update(Post).where(Post.id.in_(ids))
                      .values(sentiment_status="pending", sentiment_attempts=0))
        s.commit()
        return len(ids)


def reset_failed() -> int:
    """failed 글을 다시 pending으로 (프롬프트를 고친 뒤 다시 시도할 때)."""
    from db.models import Post
    from db.session import SessionLocal

    with SessionLocal() as s:
        res = s.execute(update(Post).where(Post.sentiment_status == "failed")
                        .values(sentiment_status="pending", sentiment_attempts=0))
        s.commit()
        return res.rowcount


# ---------------------------------------------------------------------------
# 3. 한 회차 실행
# ---------------------------------------------------------------------------

@dataclass
class ClassifyReport:
    candidates: int = 0                  # 이번 회차에 꺼낸 대기 글 수
    calls: int = 0                       # LLM 호출 수
    classified: int = 0                  # 저장한 글 수
    counts: dict[str, int] = field(default_factory=lambda: {k: 0 for k in LABELS})
    left_pending: int = 0                # 이번에 못 하고 남은 글 (다음 회차에 다시)
    marked_failed: int = 0               # 이번에 failed로 바뀐 글
    problems: list[str] = field(default_factory=list)
    stopped: str | None = None           # 회차를 중간에 멈춘 이유

    def summary(self) -> str:
        c = self.counts
        text = (f"분류 {self.classified}/{self.candidates}건 (호재 {c['bullish']}, 악재 {c['bearish']}, "
                f"중립 {c['neutral']}) · 호출 {self.calls}회 · 남음 {self.left_pending} · 실패처리 {self.marked_failed}")
        if self.stopped:
            text += f" · 중단: {self.stopped}"
        return text


def make_llm(fake: bool = False):
    """실제 Gemini 또는 가짜 분류기. 모델은 SENTIMENT_MODEL → LLM_MODEL → 기본값 순서로 정합니다."""
    if fake:
        from sentiment.fake import KeywordFakeLLM
        return KeywordFakeLLM()
    from rag.llm import GeminiLLM
    # 10건 × (번역 제목 + 번역 발췌 최대 400자 + 이유 60자) → 넉넉히 8192 토큰. 배치 작업이라 재시도를 조금 더 허용.
    return GeminiLLM(model=os.getenv("SENTIMENT_MODEL") or None, schema=RESULT_SCHEMA,
                     max_output_tokens=8192, max_retries=3, timeout_sec=90.0)


def run_classification(llm=None, batch_size: int = BATCH_SIZE, max_calls: int | None = MAX_CALLS_PER_RUN,
                       fake: bool = False, interval: float = CALL_INTERVAL_SEC,
                       sleep: Callable[[float], None] = time.sleep) -> ClassifyReport:
    """대기 중인 글을 분류합니다. max_calls=None이면 대기 글이 없어질 때까지 (백필)."""
    from rag.llm import LLMError

    report = ClassifyReport()
    try:
        llm = llm or make_llm(fake)
    except LLMError as e:                            # 예: 키 없음 → 분류만 건너뛰고 수집은 계속
        report.stopped = str(e)
        return report

    limit = batch_size * max_calls if max_calls else None
    articles = pending_articles(limit)
    report.candidates = len(articles)
    batches = [articles[i:i + batch_size] for i in range(0, len(articles), batch_size)]

    for n, batch in enumerate(batches):
        if n > 0:
            sleep(interval)                          # 분당 한도를 넘지 않게 호출 사이를 띄움
        ids = [a.id for a in batch]
        report.calls += 1
        try:
            labels, problems = classify_batch(llm, batch)
        except LLMError as e:
            if e.retryable or e.code in STOP_CODES:
                # 한도 초과·일시 장애·설정 오류: 남은 묶음도 같은 이유로 실패할 것이므로 여기서 멈춤
                report.stopped = str(e)
                break
            report.problems.append(f"묶음 {n + 1}: {e}")
            report.marked_failed += record_failures(ids)
            continue
        except ResponseError as e:
            report.problems.append(f"묶음 {n + 1}: {e}")
            report.marked_failed += record_failures(ids)
            continue

        report.problems += [f"묶음 {n + 1}: {p}" for p in problems]
        saved = save_labels(labels, llm.model_id)
        report.classified += saved
        for lab in labels.values():
            report.counts[lab.label] += 1
        missing = [i for i in ids if i not in labels]   # 응답에서 빠졌거나 검증에서 버려진 글
        report.marked_failed += record_failures(missing)

    report.left_pending = report.candidates - report.classified - report.marked_failed
    for p in report.problems:
        logger.warning("%s", p)
    logger.info("%s", report.summary())
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="수집 글을 LLM으로 번역하고 호재/악재/중립을 분류합니다.")
    parser.add_argument("--backfill", action="store_true", help="대기 중인 글이 없어질 때까지 분류")
    parser.add_argument("--fake", action="store_true", help="LLM 대신 키워드 규칙 가짜 분류기 (키 불필요)")
    parser.add_argument("--retry-failed", action="store_true", help="failed 글을 다시 대기(pending)로 돌린 뒤 분류")
    parser.add_argument("--translate-recent", type=int, metavar="N",
                        help="번역 안 된 예전 수집 글 중 최근 N건을 다시 가공 (분류도 새로 함)")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from app import create_app
    create_app()                                     # DB 연결 + (필요하면) 새 컬럼 추가

    if args.retry_failed:
        print(f"failed → pending: {reset_failed()}건")
    if args.translate_recent:
        print(f"번역 대기로 돌림: {requeue_untranslated(args.translate_recent)}건")
    report = run_classification(max_calls=None if args.backfill else MAX_CALLS_PER_RUN, fake=args.fake)
    print(report.summary())
    return 1 if report.stopped else 0


if __name__ == "__main__":
    sys.exit(main())
