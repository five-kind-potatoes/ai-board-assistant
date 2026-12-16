"""임계값(RAG_MIN_SIMILARITY)을 정하기 위한 측정 도구.

data/rag_eval.json의 질문을 하나씩 검색해서, 질문마다 "가장 높은 유사도"를 표로 보여 줍니다.
  - answerable   (게시글에 근거가 있는 질문): 높게 나와야 함
  - unanswerable (근거가 없는 질문):        낮게 나와야 함
두 그룹이 갈라지는 지점이 임계값 후보입니다. 임계값을 0.30~0.90으로 바꿔 가며
"틀린 질문에 답하는 경우"와 "맞는 질문을 거절하는 경우"가 몇 개인지도 표로 봅니다.

실행: python -m rag.tune          (진짜 Gemini. 질문 개수만큼 임베딩 API를 호출합니다)
      python -m rag.tune --fake   (API 없이 구조만 확인. 숫자는 의미 없음)
임계값 적용 전 순위를 보려고 threshold=0으로 검색합니다.
"""
import argparse
import json
import sys
from pathlib import Path

from rag.index import build_embedder, chroma_path, open_collection
from rag.retrieve import retrieve

EVAL_FILE = Path(__file__).resolve().parent.parent / "data" / "rag_eval.json"


def measure(embedder, col, items: list[dict]) -> list[dict]:
    rows = []
    for item in items:
        res = retrieve(item["q"], embedder, col, threshold=0.0)
        top = res.hits[0] if res.hits else None
        ids = [h.post_id for h in res.hits]
        rows.append({
            "q": item["q"],
            "best": res.best_similarity or 0.0,
            "top_post": top.post_id if top else None,
            "post_ids": ids,
            "expected": item.get("expected"),
            "found": bool(set(ids) & set(item["expected"])) if item.get("expected") else None,
            "coins": res.coins,
            "relaxed": res.relaxed,
        })
    return rows


def sweep(answerable: list[dict], unanswerable: list[dict], start=0.30, stop=0.90, step=0.05):
    """임계값 후보마다: 맞는 질문 중 거절된 수, 근거 없는 질문 중 답하게 된 수."""
    out = []
    t = start
    while t <= stop + 1e-9:
        rejected = sum(1 for r in answerable if r["best"] < t or not r["found"])
        accepted = sum(1 for r in unanswerable if r["best"] >= t)
        out.append((round(t, 2), rejected, accepted))
        t += step
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="검색 유사도를 측정해서 임계값을 정하는 도구")
    parser.add_argument("--fake", action="store_true", help="API 없이 가짜 임베딩으로 실행 (구조 확인용)")
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    import chromadb
    from rag.embedding import EmbeddingError

    data = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    try:
        embedder = build_embedder(args.fake)
        col = open_collection(chromadb.PersistentClient(path=chroma_path()), embedder)
        ans = measure(embedder, col, data["answerable"])
        unans = measure(embedder, col, data["unanswerable"])
    except EmbeddingError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2

    print(f"모델 {embedder.model_id}  컬렉션 {col.name}  chunk {col.count()}개\n")
    print("[근거가 있는 질문]  best=가장 높은 유사도, top=1등 글 id, 정답=정답 글이 상위 결과에 있는지")
    for r in ans:
        mark = "O" if r["found"] else "X"
        print(f"  {r['best']:.3f}  top={r['top_post']!s:>4}  정답 {mark}  {r['q']}")
    print("\n[근거가 없는 질문]")
    for r in unans:
        print(f"  {r['best']:.3f}  top={r['top_post']!s:>4}  {r['q']}")

    lo = min(r["best"] for r in ans)
    hi = max(r["best"] for r in unans)
    print(f"\n근거 있는 질문의 최저 유사도 {lo:.3f}, 근거 없는 질문의 최고 유사도 {hi:.3f}")
    if hi < lo:
        print(f"→ 두 그룹이 갈라집니다. 임계값 후보: {(lo + hi) / 2:.3f} ({hi:.3f} ~ {lo:.3f} 사이)")
    else:
        print("→ 두 그룹이 겹칩니다. 아래 표에서 거절/오답 개수를 비교해 고르세요.")
    print("\n임계값별 결과 (거절 = 맞는 질문인데 근거 부족으로 막힘, 오답 = 근거 없는 질문인데 답하게 됨)")
    for t, rejected, accepted in sweep(ans, unans):
        print(f"  {t:.2f}  거절 {rejected}/{len(ans)}  오답 {accepted}/{len(unans)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
