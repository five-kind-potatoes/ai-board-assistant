"""RAG 5단계 (3/4): 검색 결과로 답변을 만들고 검증합니다. RAG의 마지막 조각입니다.

흐름
    질문 → retrieve (4단계)
      ├ 통과한 chunk 0개 → LLM을 부르지 않고 고정 문구 "근거 부족"       (reason = no_hits)
      └ 있음 → 프롬프트 → LLM(JSON) → 검증
                 ├ LLM이 "근거 부족"이라 함                              (reason = llm_insufficient)
                 ├ 답변에 유효한 [n] 인용이 하나도 없음                  (reason = no_valid_citation)
                 └ 통과 → 인용된 근거만 sources에 담아 응답

"근거 부족"이 되는 모든 경우에 LLM을 다시 부르지 않습니다 (무료 한도 절약, temperature=0이라 재시도해도 같음).
LLM이 낸 출력은 믿지 않고 코드가 검사합니다: JSON 모양, 인용 번호가 실제로 준 근거 안에 있는지.
"""
import json
import re

from rag.embedding import Embedder
from rag.llm import LLM, LLMError
from rag.prompt import build_prompt
from rag.retrieve import RetrievalResult, retrieve

INSUFFICIENT_ANSWER = "저장된 게시글에서 질문에 답할 근거를 찾지 못했습니다. 다른 표현으로 다시 질문해 보세요."
_CITATION = re.compile(r"\[(\d+)\]")


def parse_llm_json(raw: str) -> dict:
    """LLM 응답 문자열 → dict. 모양이 틀리면 LLMError (형식 불량은 다시 불러도 소용없으므로 retryable=False)."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        raise LLMError("LLM 응답이 JSON이 아닙니다.") from None
    if (not isinstance(data, dict) or not isinstance(data.get("answer"), str)
            or not isinstance(data.get("enough_evidence"), bool)):
        raise LLMError("LLM 응답에 answer(문자열)와 enough_evidence(true/false)가 필요합니다.")
    return data


def verify_citations(answer: str, allowed: set[int]) -> tuple[str, list[int]]:
    """답변 속 [n] 중 우리가 준 근거 번호(allowed)에 없는 것은 지우고, 유효한 번호를 처음 나온 순서대로 돌려줍니다.

    예) allowed={1,2}, "ETF 유입 [1][7]" → ("ETF 유입 [1]", [1])   (7번은 준 적 없는 출처라 제거)
    """
    cited: list[int] = []

    def keep_or_drop(m: re.Match) -> str:
        n = int(m.group(1))
        if n not in allowed:
            return ""
        if n not in cited:
            cited.append(n)
        return m.group(0)

    return _CITATION.sub(keep_or_drop, answer).strip(), cited


def _filter_info(res: RetrievalResult) -> dict:
    return {"coins": res.coins, "relaxed": res.relaxed}


def _insufficient(res: RetrievalResult, model: str, reason: str) -> dict:
    return {
        "answer": INSUFFICIENT_ANSWER,
        "insufficient_evidence": True,
        "reason": reason,
        "sources": [],
        "filter": _filter_info(res),
        "model": model,
    }


def answer_question(question: str, embedder: Embedder, col, llm: LLM,
                    k: int | None = None, threshold: float | None = None) -> dict:
    """질문 하나 → 응답 dict. 5단계의 핵심 함수입니다."""
    # ① 검색 (질문 검사, 임베딩, 코인 필터, 임계값은 4단계가 처리)
    res = retrieve(question, embedder, col, k=k, threshold=threshold)
    if res.insufficient:                                   # 근거 0개 → LLM 호출 없이 종료
        return _insufficient(res, llm.model_id, "no_hits")

    # ② 프롬프트 → LLM → 형식 검사
    system, user = build_prompt(res.question, res.hits)
    data = parse_llm_json(llm.generate(system, user))

    # ③ LLM이 스스로 "근거 부족"이라고 한 경우
    if not data["enough_evidence"]:
        return _insufficient(res, llm.model_id, "llm_insufficient")

    # ④ 인용 검증: 준 적 없는 번호는 지우고, 유효한 인용이 하나도 없으면 출처를 알 수 없는 답이므로 버림
    answer, cited = verify_citations(data["answer"], allowed=set(range(1, len(res.hits) + 1)))
    if not answer or not cited:
        return _insufficient(res, llm.model_id, "no_valid_citation")

    sources = []
    for n in cited:
        h = res.hits[n - 1]
        sources.append({
            "number": n,
            "post_id": h.post_id,
            "title": h.title,
            "kind": h.kind,
            "similarity": round(h.similarity, 3),
            "url": f"/posts/{h.post_id}",
        })
    return {
        "answer": answer,
        "insufficient_evidence": False,
        "reason": None,
        "sources": sources,
        "filter": _filter_info(res),
        "model": llm.model_id,
    }
