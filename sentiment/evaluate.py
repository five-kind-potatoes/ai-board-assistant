"""감성 분류 정확도 평가: 사람이 라벨을 붙인 실제 기사로 LLM 결과를 채점합니다.

평가 파일 data/sentiment_eval.json:
  {"items": [{"source_url": "...", "title": "...", "expected": "bullish|bearish|neutral|null", "note": ""}]}
  - 발췌문은 파일에 넣지 않습니다 (공개 레포에 기사 내용을 옮기지 않기 위해). 채점할 때 DB에서 source_url로 찾아 씁니다.
    DB에 없으면 제목만으로 분류합니다.
  - expected가 null인 항목은 아직 라벨 전이라 건너뜁니다.

순서:
  1) python -m sentiment.evaluate --export 30   최근 수집 글 30개를 라벨 빈칸(null)으로 내보냄
  2) 사람이 expected를 채움 (애매하면 neutral, 이유는 note에)
  3) python -m sentiment.evaluate               LLM으로 분류해서 채점 (호출 = 항목 수 / 10, 30개면 3회)
     python -m sentiment.evaluate --fake        키워드 가짜 분류기로 채점 (비교 기준)

보는 숫자:
  - 정확도 vs "전부 중립" 기준선: 중립이 많은 데이터에서는 다 중립이라고 찍어도 정확도가 높게 나옵니다.
    LLM이 이 기준선보다 확실히 높아야 의미가 있습니다.
  - 라벨별 정밀도/재현율과 혼동행렬: 특히 "호재를 악재로"(정반대) 틀린 개수가 0에 가까워야 합니다.
    중립과 헷갈리는 것보다 정반대로 틀리는 쪽이 사용자에게 훨씬 해롭습니다.
"""
import argparse
import json
import sys
import time
from pathlib import Path
from typing import Callable

from sentiment.classify import (BATCH_SIZE, CALL_INTERVAL_SEC, Article, ResponseError, classify_batch,
                                make_llm)
from sentiment.prompt import LABELS

# 503(과부하)·429가 재시도 후에도 계속될 때, 묶음 하나를 다시 시도하기 전에 기다리는 시간(초).
# 평가는 한 번 돌릴 때 끝까지 가는 게 중요해서, 수집기(회차 중단)보다 끈질기게 기다립니다.
BATCH_RETRY_WAITS = (15.0, 30.0)


class EvalAborted(RuntimeError):
    """평가를 끝까지 못 함 (Gemini가 계속 과부하이거나 키 오류)."""


EVAL_FILE = Path(__file__).resolve().parent.parent / "data" / "sentiment_eval.json"


def load_items(path: Path = EVAL_FILE) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["items"]


def export_recent(n: int, path: Path = EVAL_FILE, force: bool = False) -> int:
    """최근 수집 글 n개를 라벨 빈칸으로 내보냅니다. 이미 라벨을 붙인 파일을 실수로 덮어쓰지 않게 막습니다."""
    from sqlalchemy import select

    from db.models import Post
    from db.session import SessionLocal

    if path.exists() and not force:
        raise SystemExit(f"{path.name}이(가) 이미 있습니다. 덮어쓰려면 --force를 붙이세요.")
    with SessionLocal() as s:
        posts = s.scalars(select(Post).where(Post.author == "collector")
                          .order_by(Post.created_at.desc()).limit(n)).all()
        items = [{"source_url": p.source_url, "title": p.title, "expected": None, "note": ""} for p in posts]
    path.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(items)


def to_articles(items: list[dict]) -> list[Article]:
    """평가 항목 → Article. id는 파일 안 순번(0, 1, 2, ...). 발췌문·코인은 DB에서 source_url로 찾습니다."""
    from sqlalchemy import select

    from db.models import Post
    from db.session import SessionLocal

    urls = [it["source_url"] for it in items]
    with SessionLocal() as s:
        by_url = {p.source_url: p for p in s.scalars(select(Post).where(Post.source_url.in_(urls)))}
    out = []
    for i, it in enumerate(items):
        p = by_url.get(it["source_url"])
        excerpt = (p.summary_original or p.summary) if p else ""      # 원문 발췌 (번역문 아님)
        out.append(Article(i, it["title"], excerpt, (p.source if p else "") or "",
                           [c.symbol for c in p.coins] if p else []))
    return out


def score(expected: list[str], predicted: list[str | None]) -> dict:
    """정확도, 전부-중립 기준선, 라벨별 정밀도/재현율, 혼동행렬. predicted의 None = 응답 누락(오답 처리)."""
    n = len(expected)
    confusion = {e: {p: 0 for p in (*LABELS, None)} for e in LABELS}
    for e, p in zip(expected, predicted):
        confusion[e][p] += 1
    correct = sum(confusion[l][l] for l in LABELS)
    per_label = {}
    for l in LABELS:
        tp = confusion[l][l]
        pred_l = sum(confusion[e][l] for e in LABELS)
        true_l = sum(confusion[l].values())
        per_label[l] = {"precision": tp / pred_l if pred_l else None, "recall": tp / true_l if true_l else None}
    return {
        "n": n,
        "accuracy": correct / n if n else 0.0,
        "baseline_all_neutral": expected.count("neutral") / n if n else 0.0,
        "opposite_errors": confusion["bullish"]["bearish"] + confusion["bearish"]["bullish"],
        "missing": sum(confusion[e][None] for e in LABELS),
        "per_label": per_label,
        "confusion": confusion,
    }


def _classify_patiently(llm, batch: list[Article], sleep: Callable[[float], None]):
    """묶음 하나 분류. 일시 오류(503/429)면 15초, 30초 기다렸다 다시. 그래도 안 되면 EvalAborted."""
    from rag.llm import LLMError

    for wait in (*BATCH_RETRY_WAITS, None):
        try:
            return classify_batch(llm, batch)
        except LLMError as e:
            if not e.retryable:
                raise EvalAborted(str(e)) from None          # 키·모델 오류: 기다려도 같음
            if wait is None:
                raise EvalAborted(f"Gemini가 계속 응답하지 않습니다. 몇 분 뒤 다시 실행하세요. ({e})") from None
            print(f"  Gemini 일시 오류({e.code}). {wait:.0f}초 기다렸다 다시 시도합니다…")
            sleep(wait)


def evaluate(items: list[dict], llm, sleep: Callable[[float], None] = time.sleep) -> tuple[dict, list[dict]]:
    """라벨 있는 항목만 분류·채점합니다. 돌려주는 것: (점수, 틀린 항목 목록)."""
    items = [it for it in items if it.get("expected") in LABELS]
    articles = to_articles(items)
    predicted: dict[int, tuple[str, str]] = {}
    for i in range(0, len(articles), BATCH_SIZE):
        if i:
            sleep(CALL_INTERVAL_SEC)                     # 분당 한도 아래로 간격
        try:
            labels, _ = _classify_patiently(llm, articles[i:i + BATCH_SIZE], sleep)
        except ResponseError:
            continue                                     # 묶음 전체 누락으로 채점
        predicted.update({k: (v.label, v.reason) for k, v in labels.items()})
    expected = [it["expected"] for it in items]
    preds = [predicted.get(a.id, (None, ""))[0] for a in articles]
    wrong = [{"title": it["title"], "expected": e, "predicted": p, "reason": predicted.get(i, (None, ""))[1]}
             for i, (it, e, p) in enumerate(zip(items, expected, preds)) if e != p]
    return score(expected, preds), wrong


def _pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


def print_report(result: dict, wrong: list[dict], model_id: str) -> None:
    print(f"모델 {model_id} · 평가 {result['n']}건")
    print(f"정확도 {_pct(result['accuracy'])} (전부 중립 기준선 {_pct(result['baseline_all_neutral'])}) · "
          f"정반대 오답 {result['opposite_errors']} · 응답 누락 {result['missing']}")
    for l, m in result["per_label"].items():
        print(f"  {l:8s} 정밀도 {_pct(m['precision']):>4s} 재현율 {_pct(m['recall']):>4s}")
    print("혼동행렬 (행=정답, 열=예측):")
    print("           " + " ".join(f"{p or '누락':>8s}" for p in (*LABELS, None)))
    for e, row in result["confusion"].items():
        print(f"  {e:8s} " + " ".join(f"{row[p]:>8d}" for p in (*LABELS, None)))
    for w in wrong:
        print(f"  ✗ [{w['expected']} → {w['predicted']}] {w['title'][:60]} | {w['reason']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="감성 분류 정확도 평가")
    parser.add_argument("--export", type=int, metavar="N", help="최근 수집 글 N개를 라벨 빈칸으로 내보내기")
    parser.add_argument("--force", action="store_true", help="--export 때 기존 파일 덮어쓰기")
    parser.add_argument("--fake", action="store_true", help="키워드 가짜 분류기로 채점 (비교 기준, 키 불필요)")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    from app import create_app
    create_app()

    if args.export:
        print(f"{export_recent(args.export, force=args.force)}건을 {EVAL_FILE.name}에 내보냈습니다. expected를 채워 주세요.")
        return 0
    items = load_items()
    if not any(it.get("expected") in LABELS for it in items):
        print("라벨(expected)이 붙은 항목이 없습니다.")
        return 1
    llm = make_llm(fake=args.fake)
    try:
        result, wrong = evaluate(items, llm)
    except EvalAborted as e:
        print(f"평가 중단: {e}")                          # 긴 traceback 대신 한 줄로
        return 1
    print_report(result, wrong, llm.model_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
