"""RAG: 감자밭 기록을 조각(chunk)으로 나누고 임베딩해서 저장해요.

흐름
  원본(글, 댓글, 팀 회고, 코어타임) → 조각 텍스트 만들기 → OpenAI 임베딩 → chunks 컬렉션

- 조각마다 앞머리(종류, 제목, 작성자, 날짜, 스프린트 기간, 글이면 태그)를 붙여서 조각만 봐도 맥락을 알 수 있게 해요.
- 스프린트 번호는 바뀔 수 있어서 "S2" 대신 기간(12/17~12/20)을 적어요.
- 키가 없거나 임베딩 API가 실패해도 조각은 저장해요. 이때 embedding은 None이고,
  나중에 reindex_failed()로 채워요.
- 원본을 쓰고, 고치고, 지울 때마다 services/에서 sync_*, remove_* 함수를 불러 조각을 맞춰요.
  이 함수들은 어떤 오류가 나도 예외를 내지 않아서, 원본 저장을 막지 않아요.
- 검색(search)은 질문을 임베딩해서 코사인 유사도로 가장 비슷한 조각을 찾아요 (계산은 Python에서).
- 답변(answer)은 찾은 조각만 근거로 채팅 모델이 답하고, 답에 쓴 근거를 같이 돌려줘요.
  9단계 에이전트는 search()를 "감자밭 검색 도구"로 가져다 써요.
- 검색은 기간과 원본 종류로 좁힐 수 있고, 가장 비슷한 조각의 점수가 MIN_SCORE보다 낮으면 근거가 부족하다고 봐요 (9-4).
"""
import functools
import logging
import math
import os
import re
from datetime import date

from openai import OpenAI, OpenAIError

from db import now_utc
from repositories import chunks as chunks_repo
from repositories import core_times as core_times_repo
from repositories import members as members_repo
from repositories import posts as posts_repo
from repositories import sprints as sprints_repo

log = logging.getLogger(__name__)

CHUNK_SIZE = 500     # 본문을 나누는 기준 글자 수 (앞머리는 빼고)
EMBED_BATCH = 100    # 임베딩 API 한 번에 보내는 조각 수

SOURCE_LABELS = {
    "post": "회고 글",
    "comment": "댓글",
    "sprint_retro": "스프린트 팀 회고",
    "core_time": "코어타임",
}

UNKNOWN_MEMBER = "(지금은 없는 팀원)"

TOP_K = 5            # 검색해서 근거로 쓰는 조각 수
NOT_FOUND = "기록에서 찾지 못했어요."

# 근거 부족 기준: 가장 비슷한 조각의 점수가 이보다 낮으면 관련 기록이 없다고 봐요 (9-4).
# 노트북에서 기록에 있는 질문은 0.46~0.62, 없는 질문은 0.28~0.40이 나와서 그 사이로 정했어요
MIN_SCORE = 0.42
NOT_ENOUGH = "관련 기록이 부족해서 답하지 못했어요. 기록에서 찾지 못했어요."


# ---------- 임베딩 ----------

def _client():
    """키가 있으면 OpenAI 클라이언트, 없으면 None. 키는 부를 때마다 환경 변수에서 다시 읽어요.
    글을 저장할 때 기다리지 않게 시간 제한을 짧게 둬요 (실패하면 나중에 reindex --failed)."""
    key = os.getenv("OPENAI_API_KEY", "").strip()
    return OpenAI(api_key=key, timeout=10, max_retries=1) if key else None


def embed_texts(texts):
    """텍스트 목록의 임베딩 목록. 키가 없거나 API가 실패하면 None (예외를 내지 않아요)."""
    if not texts:
        return []
    client = _client()
    model = os.getenv("OPENAI_EMBED_MODEL", "").strip()
    if client is None or not model:
        log.warning("OPENAI_API_KEY나 OPENAI_EMBED_MODEL이 없어서 임베딩을 건너뛰어요.")
        return None
    try:
        vectors = []
        for i in range(0, len(texts), EMBED_BATCH):
            res = client.embeddings.create(model=model, input=texts[i:i + EMBED_BATCH])
            vectors.extend(d.embedding for d in sorted(res.data, key=lambda d: d.index))
        return vectors
    except OpenAIError as e:
        log.warning("임베딩 API가 실패했어요: %s", e)
        return None


# ---------- 텍스트 나누기 ----------

def _cut_point(line, size):
    """size 안에서 자르기 좋은 곳 (문장 끝 > 띄어쓰기). 마땅한 곳이 없으면 size."""
    window = line[:size]
    for marks in ((". ", "! ", "? ", "요 ", "다 "), (", ", " ")):
        best = max(window.rfind(m) for m in marks)
        if best >= size // 2:
            return best + 1
    return size


def split_text(text, size=CHUNK_SIZE):
    """본문을 size 안팎의 조각으로 나눠요. 줄(문단) 단위로 모으고, 너무 긴 줄은 문장 단위로 잘라요."""
    units = []
    for line in (text or "").splitlines():
        line = line.strip()
        while len(line) > size:
            cut = _cut_point(line, size)
            units.append(line[:cut].strip())
            line = line[cut:].strip()
        if line:
            units.append(line)

    pieces, current = [], ""
    for unit in units:
        if current and len(current) + 1 + len(unit) > size:
            pieces.append(current)
            current = unit
        else:
            current = f"{current}\n{unit}" if current else unit
    if current:
        pieces.append(current)
    return pieces


# ---------- 원본 → 조각 (DB에 쓰지 않는 순수 함수) ----------

def _local_date(dt):
    """저장된 UTC 시간을 이 컴퓨터 시간대의 날짜 문자열로."""
    return dt.astimezone().date().isoformat() if dt else ""


def _short_date(iso):
    """'2026-12-17' → '12/17'"""
    return f"{int(iso[5:7])}/{int(iso[8:10])}" if iso else ""


def sprint_period(sprint):
    """스프린트 기간 문자열 (예: '12/17~12/20'). 스프린트가 없으면 빈 문자열."""
    if not sprint:
        return ""
    return f"{_short_date(sprint['start_date'])}~{_short_date(sprint['end_date'])}"


def _make_chunks(source_type, source_id, header, body, url, date, post_id=None):
    """앞머리 + 나눈 본문으로 조각 문서들을 만들어요 (embedding은 아직 None)."""
    pieces = split_text(body) or [""]
    total = len(pieces)
    docs = []
    for seq, piece in enumerate(pieces):
        head = f"{header} ({seq + 1}/{total})" if total > 1 else header
        docs.append({
            "source_type": source_type,
            "source_id": source_id,
            "post_id": post_id,
            "seq": seq,
            "text": f"{head}\n{piece}".strip(),
            "url": url,
            "date": date,
            "embedding": None,
            "created_at": now_utc(),
        })
    return docs


def _header(source_type, *parts):
    return f"[{SOURCE_LABELS[source_type]}] " + " · ".join(p for p in parts if p)


def build_post_chunks(post, author_name, sprint=None):
    date = _local_date(post.get("created_at"))
    period = sprint_period(sprint)
    tags = post.get("tags") or []
    header = _header("post", post.get("title", ""), author_name, date,
                     f"스프린트 {period}" if period else "",
                     "태그 " + ", ".join(f"#{t}" for t in tags) if tags else "")
    return _make_chunks("post", post["_id"], header, post.get("content", ""),
                        f"/posts/{post['_id']}", date, post_id=post["_id"])


def build_comment_chunks(comment, author_name, post):
    date = _local_date(comment.get("created_at"))
    header = _header("comment", f"'{post.get('title', '')}' 글에 단 댓글", author_name, date)
    return _make_chunks("comment", comment["_id"], header, comment.get("content", ""),
                        f"/posts/{post['_id']}", date, post_id=post["_id"])


def build_sprint_chunks(sprint):
    retro = sprint.get("retro") or {}
    lines = [f"목표: {sprint.get('goal', '')}"]
    for label, items in (("Keep", retro.get("keep", [])),
                         ("Problem", retro.get("problem", [])),
                         ("Try", [t["text"] for t in sprint.get("tries", [])])):
        if items:
            lines.append(f"{label}:")
            lines.extend(f"- {item}" for item in items)
    if sprint.get("note"):
        lines.append(f"메모: {sprint['note']}")
    header = _header("sprint_retro", f"스프린트 {sprint_period(sprint)}")
    return _make_chunks("sprint_retro", sprint["_id"], header, "\n".join(lines),
                        f"/sprints?id={sprint['_id']}", sprint["start_date"])


def build_core_time_chunks(core_time):
    lines = [f"주제: {core_time.get('topic', '')}"]
    if core_time.get("time"):
        lines.append(f"시간: {core_time['time']}")
    if core_time.get("note"):
        lines.append(f"메모: {core_time['note']}")
    header = _header("core_time", core_time["date"])
    return _make_chunks("core_time", core_time["_id"], header, "\n".join(lines),
                        "/coretime", core_time["date"])


# ---------- 저장 ----------

def _attach_embeddings(docs):
    """조각 문서에 임베딩을 붙여요. 실패하면 None인 채로 두고 False를 돌려줘요."""
    vectors = embed_texts([d["text"] for d in docs])
    if vectors is None:
        return False
    for doc, vector in zip(docs, vectors):
        doc["embedding"] = vector
    return True


def build_all_chunks():
    """감자밭의 모든 원본으로 조각 문서를 만들어요 (DB에 쓰지 않아요)."""
    names = {m["_id"]: m["name"] for m in members_repo.list_all()}
    sprints = {s["_id"]: s for s in sprints_repo.list_all()}
    posts = {p["_id"]: p for p in posts_repo.list_all()}

    docs = []
    for post in posts.values():
        docs += build_post_chunks(post, names.get(post.get("author_id"), UNKNOWN_MEMBER),
                                  sprints.get(post.get("sprint_id")))
    for comment in posts_repo.list_all_comments():
        post = posts.get(comment.get("post_id"))
        if post:  # 글이 지워졌는데 남은 댓글은 건너뛰어요
            docs += build_comment_chunks(
                comment, names.get(comment.get("author_id"), UNKNOWN_MEMBER), post)
    for sprint in sprints.values():
        docs += build_sprint_chunks(sprint)
    for core_time in core_times_repo.list_all():
        docs += build_core_time_chunks(core_time)
    return docs


def reindex_all():
    """조각을 모두 지우고 처음부터 다시 만들어요. 결과 요약을 돌려줘요."""
    docs = build_all_chunks()
    embedded = _attach_embeddings(docs)
    chunks_repo.delete_all()
    chunks_repo.insert_many(docs)
    return {"chunks": len(docs), "embedded": len(docs) if embedded else 0}


def reindex_failed():
    """임베딩이 없는 조각만 임베딩을 다시 만들어요. 결과 요약을 돌려줘요."""
    docs = chunks_repo.list_without_embedding()
    if not docs or not _attach_embeddings(docs):
        return {"chunks": len(docs), "embedded": 0}
    for doc in docs:
        chunks_repo.set_embedding(doc["_id"], doc["embedding"])
    return {"chunks": len(docs), "embedded": len(docs)}


# ---------- 자동 갱신 (services/에서 원본을 저장한 뒤 불러요) ----------

def _never_fail(func):
    """조각 갱신이 실패해도 원본 저장은 성공해야 해서, 오류는 기록만 하고 넘어가요."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            func(*args, **kwargs)
        except Exception:  # noqa: BLE001 — 어떤 오류든 원본 저장을 막지 않아요
            log.exception("RAG 조각 갱신에 실패했어요: %s", func.__name__)
    return wrapper


def _member_name(member_oid):
    member = members_repo.get(member_oid) if member_oid else None
    return member["name"] if member else UNKNOWN_MEMBER


def _post_docs(post):
    sprint = sprints_repo.get(post["sprint_id"]) if post.get("sprint_id") else None
    return build_post_chunks(post, _member_name(post.get("author_id")), sprint)


def _comment_docs(comment, post):
    return build_comment_chunks(comment, _member_name(comment.get("author_id")), post)


def _replace(sources):
    """[(source_type, source_id, docs), ...]의 조각을 한 번에 임베딩하고 원본별로 바꿔 끼워요."""
    _attach_embeddings([d for _, _, docs in sources for d in docs])
    for source_type, source_id, docs in sources:
        chunks_repo.replace_source(source_type, source_id, docs)


@_never_fail
def sync_post(post_oid, with_comments=False):
    """글의 조각을 다시 만들어요. 제목이 바뀌면 댓글 조각 앞머리도 바뀌어서 with_comments=True로 불러요."""
    post = posts_repo.get(post_oid)
    if post is None:
        return
    sources = [("post", post["_id"], _post_docs(post))]
    if with_comments:
        sources += [("comment", c["_id"], _comment_docs(c, post))
                    for c in posts_repo.list_comments(post["_id"])]
    _replace(sources)


@_never_fail
def remove_post(post_oid):
    """글 조각과 그 글의 댓글 조각을 지워요."""
    chunks_repo.delete_by_post(post_oid)


@_never_fail
def sync_comment(comment_oid):
    comment = posts_repo.get_comment(comment_oid)
    post = posts_repo.get(comment["post_id"]) if comment else None
    if post is None:
        return
    _replace([("comment", comment["_id"], _comment_docs(comment, post))])


@_never_fail
def remove_comment(comment_oid):
    chunks_repo.delete_source("comment", comment_oid)


@_never_fail
def sync_sprint(sprint_oid, with_posts=False):
    """팀 회고 조각을 다시 만들어요. 기간이 바뀌면 연결된 글 조각도 바뀌어서 with_posts=True로 불러요."""
    sprint = sprints_repo.get(sprint_oid)
    if sprint is None:
        return
    sources = [("sprint_retro", sprint["_id"], build_sprint_chunks(sprint))]
    if with_posts:
        sources += [("post", p["_id"], _post_docs(p)) for p in posts_repo.list_by_sprint(sprint["_id"])]
    _replace(sources)


@_never_fail
def remove_sprint(sprint_oid, unlinked_post_oids=()):
    """팀 회고 조각을 지우고, 연결이 풀린 글들의 조각을 다시 만들어요 (스프린트 기간이 빠져요)."""
    chunks_repo.delete_source("sprint_retro", sprint_oid)
    posts = [p for p in (posts_repo.get(oid) for oid in unlinked_post_oids) if p]
    _replace([("post", p["_id"], _post_docs(p)) for p in posts])


@_never_fail
def sync_core_time(date_str):
    core_time = core_times_repo.get(date_str)
    if core_time is None:
        return
    _replace([("core_time", core_time["_id"], build_core_time_chunks(core_time))])


@_never_fail
def sync_member(member_oid):
    """팀원 이름이 바뀌거나 팀원이 지워지면, 그 사람이 쓴 글과 댓글 조각의 작성자를 고쳐요."""
    sources = [("post", p["_id"], _post_docs(p)) for p in posts_repo.list_by_author(member_oid)]
    for c in posts_repo.list_comments_by_author(member_oid):
        post = posts_repo.get(c["post_id"])
        if post:
            sources.append(("comment", c["_id"], _comment_docs(c, post)))
    _replace(sources)


# ---------- 검색 ----------

class RagError(Exception):
    """검색이나 답변을 할 수 없을 때. 메시지는 화면에 그대로 보여 줘요."""


def _require_openai():
    if _client() is None:
        raise RagError("OpenAI 키가 없어서 AI 매니저를 쓸 수 없어요. .env의 OPENAI_API_KEY를 확인해 주세요.")


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _embed_query(text):
    _require_openai()
    vectors = embed_texts([text])
    if not vectors:
        raise RagError("질문을 임베딩하지 못했어요. 잠시 뒤에 다시 해 주세요.")
    return vectors[0]


def similar_posts(title, content, k=TOP_K, exclude_post_oid=None):
    """글 초안과 비슷한 회고 글 k개 (비슷한 순). [(글 ObjectId, 점수)]
    글 조각(댓글은 빼요)과 비교해서, 한 글에서는 가장 비슷한 조각의 점수를 그 글의 점수로 써요.
    초안도 글 조각처럼 "[회고 글] 제목" 앞머리를 붙여 임베딩해요. 키가 없거나 API가 실패하면 RagError."""
    vector = _embed_query(f"{_header('post', title)}\n{content}")
    best = {}
    for c in chunks_repo.list_with_embedding(source_types=["post"]):
        if c["post_id"] == exclude_post_oid:
            continue
        score = _cosine(vector, c["embedding"])
        if score > best.get(c["post_id"], -1):
            best[c["post_id"]] = score
    ranked = sorted(best.items(), key=lambda pair: pair[1], reverse=True)
    return [(post_oid, round(score, 3)) for post_oid, score in ranked[:k]]


def search(query, k=TOP_K, since=None, until=None, source_types=None):
    """질문과 가장 비슷한 조각 k개 (비슷한 순). 각 결과는 종류, 텍스트, 링크, 날짜, 유사도 점수를 담아요.
    since·until('YYYY-MM-DD'), source_types(SOURCE_LABELS의 키)로 범위를 좁히면 유사도를 계산하기 전에 걸러요.
    키가 없거나 임베딩 API가 실패하면 RagError를 내요."""
    query_vector = _embed_query(query)
    candidates = chunks_repo.list_with_embedding(source_types=source_types, since=since, until=until)
    scored = [(_cosine(query_vector, c["embedding"]), c) for c in candidates]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [{
        "source_type": c["source_type"],
        "label": SOURCE_LABELS[c["source_type"]],
        "text": c["text"],
        "url": c["url"],
        "date": c["date"],
        "score": round(score, 3),
    } for score, c in scored[:k]]


# ---------- 답변 ----------

ANSWER_INSTRUCTIONS = f"""너는 '감자밭 협업 AI 매니저'야. 팀이 남긴 기록(회고 글, 댓글, 스프린트 팀 회고, 코어타임)에서 찾은 근거만 보고 질문에 답해.

규칙
1. 근거에 있는 내용만 답해. 근거로 답할 수 없으면 다른 말 없이 "{NOT_FOUND}"라고만 답해. 추측하거나 지어내지 마.
2. 답의 문장마다 사용한 근거 번호를 [1], [2]처럼 붙여.
3. 같은 주제의 결정이 여러 번 있으면 날짜를 비교해서, 첫 문장에는 가장 최근 결정(지금 따르는 것)을 말하고, 그다음에 예전 결정에서 어떻게 바뀌었는지 짧게 덧붙여.
4. 특정 팀원을 평가하거나 서로 비교하지 마. 누가 잘했는지, 성실한지 같은 판단은 하지 말고 팀 단위의 사실로 말해.
   사람을 평가해 달라는 질문에는 평가하지 않는다고 말하고, 팀이 함께 이야기해 볼 만한 질문을 하나 제안해.
5. 한국어 해요체로, 3~5문장 안으로 짧게 답해."""


def _chat(instructions, user_input):
    client = _client()
    model = os.getenv("OPENAI_CHAT_MODEL", "").strip()
    if not model:
        raise RagError("채팅 모델이 없어요. .env의 OPENAI_CHAT_MODEL을 확인해 주세요.")
    try:
        res = client.responses.create(model=model, instructions=instructions, input=user_input, timeout=60)
    except OpenAIError as e:
        log.warning("채팅 API가 실패했어요: %s", e)
        raise RagError("답변을 만들지 못했어요. 잠시 뒤에 다시 해 주세요.") from e
    return res.output_text.strip()


def _format_sources(results):
    return "\n\n".join(f"[{i}] ({r['label']}, {r['date']})\n{r['text']}" for i, r in enumerate(results, 1))


def answer(question):
    """질문에 답해요. {"answer", "found", "sources"}를 돌려줘요.
    sources는 답에 실제로 쓴 근거만 담아요 (못 찾았으면 빈 목록). 키가 없거나 API가 실패하면 RagError."""
    results = search(question)
    if not results:
        return {"answer": NOT_FOUND, "found": False, "sources": []}
    if results[0]["score"] < MIN_SCORE:  # 가장 비슷한 조각도 관련이 적으면 LLM을 부르지 않아요
        return {"answer": NOT_ENOUGH, "found": False, "sources": []}

    user_input = (f"오늘 날짜: {date.today().isoformat()}\n\n"
                  f"근거\n{_format_sources(results)}\n\n"
                  f"질문: {question}")
    text = _chat(ANSWER_INSTRUCTIONS, user_input)

    if NOT_FOUND.rstrip(".") in text:
        return {"answer": NOT_FOUND, "found": False, "sources": []}
    cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text) if 1 <= int(n) <= len(results)})
    sources = [{**results[n - 1], "number": n} for n in cited]
    return {"answer": text, "found": True, "sources": sources}
