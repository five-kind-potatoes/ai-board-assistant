"""RAG 4단계: 질문 → 근거가 되는 chunk 찾기 (검색).

흐름
----
    질문 ─ clean_text ─ embed_query(질문용 표기) ────────┐
    질문 ─ find_coins ─ 코인 필터(where) ────────────────┤
                                                         ▼
              Chroma query: 가장 가까운 후보 chunk (거리 포함)
                                                         ▼
      유사도 = 1 - 거리 → 임계값 미만 버림 → 댓글 규칙 → 글당 최대 2개 → 상위 k개
                                                         ▼
      RetrievalResult (근거 chunk 목록 / 필터 정보 / "근거 부족" 여부)

이 단계는 LLM을 부르지 않습니다. "어떤 chunk를 근거로 줄지"까지만 정하고,
그 근거로 답을 만드는 일은 5단계입니다.

숫자 설정 (환경 변수로 바꿀 수 있음)
-------------------------------------
- RAG_TOP_K            최종 chunk 수. 기본 5.
- RAG_MIN_SIMILARITY   이 유사도 미만은 근거로 안 씀. 기본 0.68.
                       2026-12-12 Gemini(gemini-embedding-2, 768차원)로 평가 질문 22개를 측정한 결과:
                       근거 있는 질문의 최저 0.712, 근거 없는 질문의 최고 0.655 → 사이의 중간값.
                       (처음 가정한 0.5는 근거 없는 질문 7개를 전부 통과시켜서 쓸 수 없었음.)
                       질문이 22개뿐이라 여유(약 0.03)가 작습니다. 질문을 늘려 다시 측정하세요:
                       `python -m rag.tune`. 모델·차원·chunk 형식을 바꾸면 반드시 다시 측정합니다.
- 후보 수는 k의 2배. 임계값, 댓글 규칙, 글당 제한으로 걸러지고도 k개가 남을 여지를 두는 것.
"""
import os
from dataclasses import dataclass, field

from rag.aliases import find_coins
from rag.documents import clean_text
from rag.embedding import Embedder

MAX_QUESTION_CHARS = 500
MAX_CHUNKS_PER_POST = 2
# 질문에 이런 말이 있으면 "의견"을 묻는 것이므로 댓글 chunk만 걸려도 허용합니다.
OPINION_WORDS = ("댓글", "의견", "여론", "반응")


class QuestionError(ValueError):
    """질문 자체가 잘못됐을 때. message는 사용자에게 그대로 보여도 되는 한국어 문장입니다."""


class IndexEmptyError(RuntimeError):
    """검색할 색인이 비어 있을 때 (아직 python -m rag.index를 안 돌린 경우)."""


def validate_question(question: str) -> str:
    """질문을 정리(clean_text)하고 검사합니다. 정리된 질문을 돌려주고, 잘못됐으면 QuestionError."""
    q = clean_text(question) if isinstance(question, str) else ""
    if not q:
        raise QuestionError("질문을 입력해 주세요.")
    if len(q) > MAX_QUESTION_CHARS:
        raise QuestionError(f"질문이 너무 깁니다. {MAX_QUESTION_CHARS}자 이하로 줄여 주세요.")
    return q


def top_k() -> int:
    return int(os.getenv("RAG_TOP_K", "5"))


def min_similarity() -> float:
    return float(os.getenv("RAG_MIN_SIMILARITY", "0.68"))


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    post_id: int
    title: str
    kind: str              # "body" | "comments"
    similarity: float      # 1 - cosine 거리. 1에 가까울수록 질문과 비슷
    text: str              # chunk 텍스트 (헤더 포함). 5단계 프롬프트에 들어갈 내용
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RetrievalResult:
    question: str
    hits: list[Hit]                 # 최종 근거 (유사도 높은 순)
    coins: list[str]                # 질문에서 찾은 코인 (정규화된 기호)
    where: dict | None              # 마지막으로 실제 쓴 Chroma 필터
    relaxed: bool                   # 필터 결과가 없어서 필터 없이 다시 검색했는가
    best_similarity: float | None   # 임계값을 적용하기 전 가장 높은 유사도 (튜닝용)
    min_similarity: float

    @property
    def insufficient(self) -> bool:
        """근거 부족: 임계값을 넘는 chunk가 하나도 없음 → 5단계에서 "근거가 부족합니다"로 답함."""
        return not self.hits

    @property
    def posts(self) -> list[tuple[int, str]]:
        """인용할 글 목록 [(post_id, title)]. 글 단위로 중복 없이, 유사도 높은 순."""
        seen: dict[int, str] = {}
        for h in self.hits:
            seen.setdefault(h.post_id, h.title)
        return list(seen.items())


def build_where(coins: list[str]) -> dict | None:
    """코인 → Chroma 필터. 0개면 필터 없음, 1개면 그 코인, 2개 이상이면 "하나라도 있는 글"(OR).

    OR인 이유: "이더리움이랑 BTC 비교해줘" 같은 질문은 한쪽 코인만 다루는 글도 근거가 됩니다.
    (Chroma의 $or는 조건이 2개 이상일 때만 쓸 수 있어서 1개는 따로 처리합니다.)
    """
    if not coins:
        return None
    flags = [{f"coin_{c}": True} for c in coins]
    return flags[0] if len(flags) == 1 else {"$or": flags}


def _query_chroma(col, qvec: list[float], n: int, where: dict | None) -> list[Hit]:
    res = col.query(
        query_embeddings=[qvec],
        n_results=n,
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    hits = []
    for cid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append(Hit(
            chunk_id=cid,
            post_id=int(meta["post_id"]),
            title=meta.get("title", ""),
            kind=meta.get("chunk_kind", "body"),
            similarity=1.0 - float(dist),        # cosine 거리 → 유사도
            text=doc,
            metadata=meta,
        ))
    return hits                                   # Chroma가 이미 가까운 순으로 돌려줌


def select_hits(hits: list[Hit], threshold: float, k: int, opinion_question: bool) -> list[Hit]:
    """후보 chunk에서 최종 근거를 고릅니다. 순서가 중요합니다.

    ① 임계값 미만 버림
    ② 댓글 규칙: 댓글 chunk는 같은 글의 본문 chunk도 통과했을 때만 남김
                 (댓글은 의견이라서 단독 근거로 쓰지 않음. 의견을 묻는 질문이면 예외)
    ③ 똑같은 내용(content_hash)은 하나만
    ④ 글당 최대 2개
    ⑤ 상위 k개
    """
    passed = [h for h in hits if h.similarity >= threshold]                              # ①
    body_posts = {h.post_id for h in passed if h.kind == "body"}
    passed = [h for h in passed if h.kind == "body" or h.post_id in body_posts or opinion_question]   # ②

    kept: list[Hit] = []
    per_post: dict[int, int] = {}
    seen_hashes: set[str] = set()
    for h in sorted(passed, key=lambda h: h.similarity, reverse=True):
        digest = h.metadata.get("content_hash")
        if digest and digest in seen_hashes:                                             # ③
            continue
        if per_post.get(h.post_id, 0) >= MAX_CHUNKS_PER_POST:                            # ④
            continue
        kept.append(h)
        per_post[h.post_id] = per_post.get(h.post_id, 0) + 1
        if digest:
            seen_hashes.add(digest)
    return kept[:k]                                                                      # ⑤


def retrieve(
    question: str,
    embedder: Embedder,
    col,
    k: int | None = None,
    threshold: float | None = None,
) -> RetrievalResult:
    """질문 하나에 대한 근거 chunk를 찾습니다. 4단계의 핵심 함수입니다."""
    k = k or top_k()
    threshold = min_similarity() if threshold is None else threshold

    # ① 질문 검사: 빈 질문, 너무 긴 질문은 임베딩 API를 부르기 전에 막음 (한도 절약)
    q = validate_question(question)
    total = col.count()
    if total == 0:
        raise IndexEmptyError("검색할 색인이 비어 있습니다. 먼저 `python -m rag.index`를 실행하세요.")

    # ② 질문 임베딩(질문용 표기) + 코인 필터
    qvec = embedder.embed_query(q)
    coins = find_coins(q)
    where = build_where(coins)
    opinion = any(w in q for w in OPINION_WORDS)
    n = min(k * 2, total)                         # 후보 수. 컬렉션보다 많이 요청하지 않음

    # ③ 검색 → 선택
    candidates = _query_chroma(col, qvec, n, where)
    hits = select_hits(candidates, threshold, k, opinion)

    # ④ 완화: 필터를 걸었는데 근거가 없으면 필터 없이 한 번 더 (코인 인식이 틀렸거나 글에 태그가 없는 경우)
    relaxed = False
    if where is not None and not hits:
        candidates = _query_chroma(col, qvec, n, None)
        hits = select_hits(candidates, threshold, k, opinion)
        where, relaxed = None, True

    best = max((h.similarity for h in candidates), default=None)
    return RetrievalResult(q, hits, coins, where, relaxed, best, threshold)
