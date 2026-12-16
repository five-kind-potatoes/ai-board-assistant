"""질문 → 답변 전체 흐름(검색 + LLM)을 평가 질문으로 돌려서 "잘못된 답/잘못된 거절"을 셉니다.

data/rag_eval.json의 세 묶음
  answerable   근거가 있음 → 답해야 함, 출처에 정답 글이 있어야 함      (틀리면 "잘못된 거절" 또는 "출처 오류")
  unanswerable 근거가 없음 → 근거 부족이어야 함                          (답하면 "잘못된 답")
  tricky       검색은 통과하지만 답(숫자 등)은 글에 없음 → 근거 부족이어야 함 (답하면 "잘못된 답")

rag.tune이 "임계값만" 보는 도구라면, 이건 LLM까지 포함한 최종 점검입니다.
실행: python -m rag.evaluate [--sleep 2]    (진짜 Gemini 호출: 질문 수만큼 임베딩, 통과한 질문마다 LLM 1번)
무료 한도를 지키려고 질문 사이에 기본 2초를 쉽니다.
"""
import argparse
import json
import sys
import time

from rag.ask import answer_question
from rag.embedding import UpstreamError
from rag.index import build_embedder, chroma_path, open_collection
from rag.llm import GeminiLLM
from rag.tune import EVAL_FILE


def run(groups: dict, embedder, col, llm, sleep_sec: float) -> dict:
    stats = {"wrong_refusal": 0, "wrong_source": 0, "wrong_answer": 0, "errors": 0, "llm_calls": 0}
    for name in ("answerable", "unanswerable", "tricky"):
        print(f"\n[{name}]")
        for item in groups.get(name, []):
            try:
                out = answer_question(item["q"], embedder, col, llm)
            except UpstreamError as e:
                stats["errors"] += 1
                print(f"  오류      {item['q']}  ({str(e)[:80]})")
                time.sleep(sleep_sec)
                continue
            ids = [s["post_id"] for s in out["sources"]]
            if out["reason"] != "no_hits":
                stats["llm_calls"] += 1
            if name == "answerable":
                if out["insufficient_evidence"]:
                    stats["wrong_refusal"] += 1
                    verdict = f"잘못된 거절({out['reason']})"
                elif not set(ids) & set(item["expected"]):
                    stats["wrong_source"] += 1
                    verdict = f"출처 오류 {ids}"
                else:
                    verdict = f"OK {ids}"
            else:
                if out["insufficient_evidence"]:
                    verdict = f"OK 근거 부족({out['reason']})"
                else:
                    stats["wrong_answer"] += 1
                    verdict = f"잘못된 답 {ids}"
            print(f"  {verdict:<24} {item['q']}")
            if not out["insufficient_evidence"]:
                print(f"      → {out['answer'][:110]}")
            time.sleep(sleep_sec)
    return stats


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="검색 + LLM 전체 흐름을 평가 질문으로 점검")
    parser.add_argument("--sleep", type=float, default=2.0, help="질문 사이 대기(초). 무료 한도 보호")
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    import chromadb

    groups = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    try:
        embedder, llm = build_embedder(False), GeminiLLM()
        col = open_collection(chromadb.PersistentClient(path=chroma_path()), embedder)
    except UpstreamError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    print(f"모델 {llm.model_id}  임베딩 {embedder.model_id}  chunk {col.count()}개")
    stats = run(groups, embedder, col, llm, args.sleep)
    n = {k: len(groups.get(k, [])) for k in ("answerable", "unanswerable", "tricky")}
    print(f"\n잘못된 거절 {stats['wrong_refusal']}/{n['answerable']}, 출처 오류 {stats['wrong_source']}/{n['answerable']}, "
          f"잘못된 답 {stats['wrong_answer']}/{n['unanswerable'] + n['tricky']}, 오류 {stats['errors']}, LLM 호출 {stats['llm_calls']}회")
    return 0


if __name__ == "__main__":
    sys.exit(main())
