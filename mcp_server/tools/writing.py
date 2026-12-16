"""글쓰기 보조 tool: detect_duplicate, suggest_tags. "AI로 점검" 시나리오의 핵심입니다.

- detect_duplicate: RAG 4단계 검색(rag/retrieve.py)을 그대로 재사용합니다. 임베딩 1회, LLM 호출은 없음.
- suggest_tags:     규칙 기반. 기존 태그 사전 + 코인 별칭 사전으로 고릅니다. Gemini 호출 없음.
  (제목 다듬기처럼 "글을 새로 쓰는" 일은 Agent의 LLM이 이 결과를 보고 합니다.)
"""
import os
import re
import threading
import time
from collections import deque
from typing import Annotated, Callable

from pydantic import Field
from sqlalchemy import func, select

from db.models import Tag, post_tags
from db.session import SessionLocal
from mcp_server import validation as v
from mcp_server.errors import ToolFailure
from rag.aliases import find_coins
from rag.embedding import UpstreamError
from rag.index import IndexMismatchError
from rag.retrieve import MAX_QUESTION_CHARS, IndexEmptyError, QuestionError, min_similarity, retrieve


def dup_thresholds() -> dict:
    """중복 판정 기준 (임시값, 2026-12-14 J 승인). 실제 뉴스로 다시 재서 바꿀 예정.

    RAG 근거 기준(0.68)은 "같은 주제" 수준이라 중복 판정에는 낮습니다. 그래서 단계를 셋으로 나눕니다.
      similarity ≥ high   → 거의 같은 내용 (중복 가능성 높음)
      similarity ≥ medium → 많이 겹침
      similarity ≥ related(RAG 기준) → 관련 글 (참고용)
    """
    return {
        "high": float(os.getenv("MCP_DUP_HIGH", "0.85")),
        "medium": float(os.getenv("MCP_DUP_MEDIUM", "0.75")),
        "related": min_similarity(),
    }


RECOMMEND = {
    "high": "거의 같은 내용의 글이 이미 있습니다. 새 글보다 그 글에 댓글로 의견을 남기는 것을 권합니다.",
    "medium": "겹치는 글이 있습니다. 기존 글과 다른 점(새 근거, 다른 관점)을 분명히 하면 새 글로 올려도 됩니다.",
    "low": "비슷한 글이 없습니다. 새 글로 올려도 됩니다.",
}


class CallLimiter:
    """최근 1분 동안 몇 번 불렀는지 세는 간단한 한도 (Gemini 무료 한도 보호). rag/service.py와 같은 방식."""

    def __init__(self, per_min: int, clock: Callable[[], float] = time.monotonic):
        self.per_min, self._clock = per_min, clock
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def take(self) -> None:
        with self._lock:
            now = self._clock()
            while self._calls and now - self._calls[0] >= 60:
                self._calls.popleft()
            if len(self._calls) >= self.per_min:
                wait = int(60 - (now - self._calls[0])) + 1
                raise ToolFailure("rate_limited", f"중복 검사 호출이 너무 많습니다. 약 {wait}초 뒤에 다시 시도하세요.")
            self._calls.append(now)


class SimilarSearch:
    """초안 텍스트 → RetrievalResult. 임베딩과 Chroma는 첫 호출 때 만듭니다 (키가 없어도 서버는 뜨도록)."""

    def __init__(self, embedder=None, open_col: Callable | None = None, limiter: CallLimiter | None = None):
        self._embedder, self._open_col = embedder, open_col
        self.limiter = limiter or CallLimiter(int(os.getenv("MCP_DUP_RATE_PER_MIN", "10")))
        self._lock = threading.Lock()

    def _setup(self):
        with self._lock:
            if self._embedder is None:
                from rag.index import build_embedder
                self._embedder = build_embedder(fake=os.getenv("MCP_FAKE_EMBEDDINGS") == "1")
            if self._open_col is None:
                import chromadb
                from rag.index import chroma_path, open_collection
                client = chromadb.PersistentClient(path=chroma_path())
                self._open_col = lambda emb: open_collection(client, emb)
        return self._embedder, self._open_col

    def __call__(self, text: str, k: int):
        self.limiter.take()                         # 한도 검사는 임베딩을 부르기 전에
        try:
            embedder, open_col = self._setup()
            # 매번 컬렉션을 새로 엽니다: 수집기가 --full로 다시 색인해도 옛 핸들로 깨지지 않게 (rag/service.py와 같은 이유)
            return retrieve(text, embedder, open_col(embedder), k=k, threshold=dup_thresholds()["related"])
        except QuestionError as e:
            raise ToolFailure("invalid_input", str(e)) from None
        except (IndexEmptyError, IndexMismatchError) as e:
            raise ToolFailure("upstream_unavailable", f"검색 색인을 쓸 수 없습니다: {e}") from None
        except UpstreamError as e:
            code = "rate_limited" if e.code == 429 else "upstream_unavailable"
            raise ToolFailure(code, f"임베딩(Gemini) 호출 실패: {e}") from None


def _level(sim: float, th: dict) -> str:
    return "high" if sim >= th["high"] else "medium" if sim >= th["medium"] else "low"


def detect_duplicate(search: SimilarSearch, title: str, body: str, k: int = 5) -> dict:
    title = v.text(title, "title", min_len=2, max_len=200)
    body = v.text(body, "body", min_len=10, max_len=5000)
    # 임베딩 질문 길이 제한(500자) 안에서 제목 + 본문 앞부분으로 비교합니다. 글의 핵심은 대개 앞쪽에 있음.
    query = f"{title}\n{body}"[:MAX_QUESTION_CHARS]
    result = search(query, k * 2)                  # 글당 chunk가 2개까지 나오므로 넉넉히
    th = dup_thresholds()

    best: dict[int, dict] = {}                     # 글마다 가장 높은 유사도 하나만
    for h in result.hits:
        if h.post_id not in best or h.similarity > best[h.post_id]["similarity"]:
            best[h.post_id] = {"post_id": h.post_id, "title": h.title, "similarity": round(h.similarity, 3),
                               "matched": h.kind}
    candidates = sorted(best.values(), key=lambda c: c["similarity"], reverse=True)[:k]
    for c in candidates:
        c["level"] = _level(c["similarity"], th)
    overall = candidates[0]["level"] if candidates else "low"
    return {
        "duplicate_level": overall,
        "recommendation": RECOMMEND[overall],
        "candidates": candidates,                   # level=low인 글은 "관련 글"로 보여 주기 좋음
        "draft_coins": result.coins,
        "compared_chars": len(query),
        "thresholds": th,
    }


# ---------- suggest_tags ----------

def _tag_vocab(limit: int = 500) -> list[tuple[str, int]]:
    """DB에 있는 태그와 쓰인 글 수 (많이 쓰인 순)."""
    with SessionLocal() as s:
        rows = s.execute(
            select(Tag.name, func.count(post_tags.c.post_id))
            .join(post_tags, post_tags.c.tag_id == Tag.id)
            .group_by(Tag.id).order_by(func.count(post_tags.c.post_id).desc()).limit(limit)
        ).all()
    return [(name, n) for name, n in rows]


def _occurrences(tag: str, text: str) -> int:
    """태그가 글에 몇 번 나오는지. 영문 태그는 단어 경계로 ("ETF"가 "ETFs"는 잡되 "BETFAIR"는 안 잡게)."""
    if re.fullmatch(r"[A-Za-z0-9]+", tag):
        return len(re.findall(rf"(?<![A-Za-z0-9]){re.escape(tag)}", text, flags=re.IGNORECASE))
    return text.lower().count(tag.lower())


def suggest_tags(title: str, body: str, max_tags: int = 5) -> dict:
    title = v.text(title, "title", min_len=2, max_len=200)
    body = v.text(body, "body", min_len=1, max_len=10000)

    scored = []
    for tag, used in _tag_vocab():
        in_title, in_body = _occurrences(tag, title), _occurrences(tag, body)
        if in_title or in_body:
            # 점수: 제목에 있으면 가중치 3, 본문 등장 횟수, 같으면 게시판에서 많이 쓰인 태그 먼저
            scored.append((in_title * 3 + in_body, used, tag, in_title, in_body))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    tags = [
        {"tag": tag, "reason": ("제목" if t else "본문") + f"에 등장 (본문 {b}회)", "used_by_posts": used}
        for _, used, tag, t, b in scored[:max_tags]
    ]
    return {
        "coins": find_coins(f"{title}\n{body}")[:5],       # 코인 태그 (별칭 → 기호: "이더리움" → ETH)
        "tags": tags,
        "note": None if tags else "게시판에 있는 태그 중 맞는 것이 없습니다. 새 태그가 필요하면 직접 제안하세요.",
    }


def register(server, deps, read_only) -> None:
    @server.tool(name="detect_duplicate", annotations=read_only)
    def _detect_duplicate(
        title: Annotated[str, Field(description="새 글 초안의 제목", max_length=200)],
        body: Annotated[str, Field(description="새 글 초안의 본문", max_length=5000)],
        k: Annotated[int, Field(ge=1, le=10, description="돌려줄 비슷한 글 수")] = 5,
    ) -> dict:
        """새 글 초안과 의미가 비슷한 기존 글을 찾아 중복 가능성(high/medium/low)을 판단합니다.
        표현이 달라도 내용이 비슷하면 찾습니다(임베딩 검색). "이 글 올려도 될까?", "AI로 점검"에 쓰세요.
        candidates의 글을 자세히 비교하려면 get_post를 부르세요.
        쓰지 마세요: 일반 질문에 답할 때(ask_board), 키워드·기간 조건 검색(search_posts)."""
        return detect_duplicate(deps.similar_search, title, body, k)

    @server.tool(name="suggest_tags", annotations=read_only)
    def _suggest_tags(
        title: Annotated[str, Field(description="글 제목", max_length=200)],
        body: Annotated[str, Field(description="글 본문", max_length=10000)],
        max_tags: Annotated[int, Field(ge=1, le=5, description="추천할 태그 수 (게시판 규칙상 최대 5)")] = 5,
    ) -> dict:
        """제목과 본문을 보고 게시판에 이미 있는 태그 중 어울리는 것과, 글에 나온 코인을 추천합니다.
        글쓰기 보조("태그 추천해줘")와 "AI로 점검"에 쓰세요. 제목 개선은 이 결과를 참고해 직접 작성하세요.
        쓰지 마세요: 이미 올라온 글의 태그를 볼 때(get_post), 제목·본문이 없을 때(사용자에게 초안을 달라고 답하세요)."""
        return suggest_tags(title, body, max_tags)
