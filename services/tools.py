"""MCP tool의 내용: 감자밭 기능을 AI가 부를 수 있는 일 단위로 묶어요.

mcp_server.py는 여기 함수들을 tool로 등록하고, 호출마다 로그를 남기기만 해요. 화면(routes/)과 같은 services/, repositories/를 불러 써요.

- "나"는 서버를 켤 때 환경 변수 POTATO_MEMBER(팀원 이름)로 정해요. tool 입력으로 팀원을 받지 않아서
  남의 할 일은 보거나 고칠 수 없어요.
- 입력 타입(문자열, 숫자, 필수 값)은 SDK가 JSON Schema로 먼저 검사해요. 여기서는 값의 규칙
  (날짜 형식, 번호 범위, 텍스트 길이)을 검사하고, 실패하면 ToolFailure(코드, 안내 문장)를 내요.
- 쓰기 tool은 오늘 할 일만 고쳐요.
- 게시판 tool(get_post, detect_duplicate, suggest_tags)은 9-2에서 더했어요. 회고 글을 읽기만 하고 고치지 않아요.
- search_records는 7단계 RAG 검색(rag.search)을 감싸요. 근거 링크는 POTATO_BASE_URL을 붙여 바로 열 수 있는 주소로 줘요.
- 결과는 JSON으로 보낼 수 있는 dict로 돌려줘요 (ObjectId, datetime 없이).
"""
import os
import re
from collections import Counter
from datetime import date

from mcp.server.mcpserver.exceptions import ToolError

from db import to_object_id
from repositories import members as members_repo
from repositories import posts as posts_repo
from repositories import sprints as sprints_repo
from services import posts as posts_service
from services import rag
from services import records as records_service

MEMBER_ENV = "POTATO_MEMBER"
BASE_URL_ENV = "POTATO_BASE_URL"
DEFAULT_BASE_URL = "http://localhost:5001"  # app.py가 뜨는 주소

QUERY_MAX = 200
SEARCH_K_MIN, SEARCH_K_MAX, SEARCH_K_DEFAULT = 1, 20, rag.TOP_K  # 기간을 정해 모아 볼 때 넉넉하게 20까지

# 중복 점검 기준 (초안과 가장 비슷한 글의 유사도). 노트북 9-2에서 샘플 초안으로 정했어요
SAME_SCORE = 0.75      # 이 이상이면 거의 같은 글 (같은 내용 초안은 0.75~0.83이었어요)
SIMILAR_SCORE = 0.5    # 이 이상이면 비슷한 글 (새 주제 초안은 0.41 이하였어요)
SIMILAR_POSTS_K = 5
PREVIEW_LENGTH = 150

# 오류 코드
NO_MEMBER = "NO_MEMBER"            # POTATO_MEMBER가 없거나 그런 팀원이 없을 때
INVALID_INPUT = "INVALID_INPUT"    # 입력값이 비었거나 형식, 범위가 틀렸을 때
NOT_FOUND = "NOT_FOUND"            # 그 번호의 할 일, 이번 스프린트, 그런 이름의 tool이 없을 때
CONFLICT = "CONFLICT"              # 번호와 텍스트가 맞지 않거나, 할 일이 꽉 찼을 때
AI_UNAVAILABLE = "AI_UNAVAILABLE"  # OpenAI 키가 없거나 API가 실패했을 때 (8-3)
INTERNAL = "INTERNAL"              # 그 밖의 오류 (자세한 내용은 서버 로그에만)


class ToolFailure(ToolError):
    """예상한 실패. 클라이언트는 "[코드] 안내 문장"을 isError: true 결과로 받아요.
    SDK의 ToolError를 이어받아서, SDK가 서버 오류(crash)로 다루지 않고 메시지를 그대로 전해 줘요."""

    def __init__(self, code, message):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


# ---------- 공통 검사 ----------

def _me():
    """POTATO_MEMBER로 정한 팀원 문서. 없으면 NO_MEMBER."""
    name = os.getenv(MEMBER_ENV, "").strip()
    if not name:
        raise ToolFailure(NO_MEMBER, f"서버를 켤 때 {MEMBER_ENV}(팀원 이름)를 정해 주세요.")
    member = members_repo.find_by_name(name)
    if member is None:
        raise ToolFailure(NO_MEMBER, f"'{name}' 팀원이 없어요. {MEMBER_ENV}를 확인해 주세요.")
    return member


def _check_date(value):
    """'YYYY-MM-DD'인지 확인해요. 비었으면 오늘."""
    if value is None or value.strip() == "":
        return date.today().isoformat()
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        raise ToolFailure(INVALID_INPUT, f"날짜는 YYYY-MM-DD 형식이어야 해요. (받은 값: {value})") from None


def _check_todo_text(value):
    text, err = records_service.check_todo_text(value)
    if err:
        raise ToolFailure(INVALID_INPUT, err)
    return text


def _member_name(member_oid):
    member = members_repo.get(member_oid)
    return member["name"] if member else "(지금은 없는 팀원)"


def _todo_list(todos):
    return [{"number": i, "text": t["text"], "done": t["done"]} for i, t in enumerate(todos, 1)]


# ---------- 할 일 ----------

def get_my_todos(date_str=None):
    """내 할 일 목록. date_str이 없으면 오늘. 번호는 1부터 매겨요."""
    me = _me()
    day = _check_date(date_str)
    todos = records_service.todos_of(me["_id"], day)
    return {
        "member": me["name"],
        "date": day,
        "todos": _todo_list(todos),
        "done_count": sum(1 for t in todos if t["done"]),
        "total": len(todos),
    }


def add_todo(text):
    """오늘 할 일 목록 끝에 하나 더해요."""
    me = _me()
    text = _check_todo_text(text)
    today = date.today().isoformat()
    try:
        number = records_service.add_todo(me["_id"], today, text)
    except records_service.TodoListFullError:
        raise ToolFailure(CONFLICT, f"할 일은 하루 {records_service.TODO_COUNT_MAX}개까지 적을 수 있어요. "
                                    "다 한 할 일을 정리한 뒤에 더해 주세요.") from None
    return {"member": me["name"], "date": today, "added": {"number": number, "text": text, "done": False}}


def set_todo_done(number, text, done=True):
    """오늘 number번 할 일의 텍스트가 text와 같을 때만 완료로 체크하거나(done=True) 해제해요(done=False)."""
    me = _me()
    if number < 1:
        raise ToolFailure(INVALID_INPUT, "할 일 번호는 1부터 시작해요.")
    text = _check_todo_text(text)
    today = date.today().isoformat()

    todos = records_service.todos_of(me["_id"], today)
    if number > len(todos):
        hint = f"오늘 할 일은 {len(todos)}개예요." if todos else "오늘 할 일이 아직 없어요."
        raise ToolFailure(NOT_FOUND, f"{number}번 할 일이 없어요. {hint}")
    if todos[number - 1]["text"] != text:
        raise ToolFailure(CONFLICT, f"{number}번 할 일은 '{todos[number - 1]['text']}'예요. "
                                    "목록이 바뀌었을 수 있으니 get_my_todos로 다시 확인해 주세요.")
    # 위에서 확인한 뒤 웹에서 목록이 바뀌었을 수도 있어서, 저장할 때 한 번 더 확인해요
    if not records_service.set_todo_done(me["_id"], today, number, text, done):
        raise ToolFailure(CONFLICT, "그사이 할 일 목록이 바뀌었어요. get_my_todos로 다시 확인해 주세요.")
    return {"member": me["name"], "date": today, "updated": {"number": number, "text": text, "done": done}}


# ---------- 스프린트 ----------

def get_current_sprint():
    """오늘이 들어 있는 스프린트와, 그 앞 스프린트 팀 회고에서 정한 Try."""
    sprint = sprints_repo.current()
    if sprint is None:
        raise ToolFailure(NOT_FOUND, "오늘 날짜에 진행 중인 스프린트가 없어요.")

    prev = sprints_repo.previous(sprint)
    return {
        "number": sprint["number"],
        "start_date": sprint["start_date"],
        "end_date": sprint["end_date"],
        "goal": sprint.get("goal", ""),
        "note": sprint.get("note", ""),
        "roles": [{"member": _member_name(r["member_id"]), "role": r["role"]}
                  for r in sprint.get("roles", [])],
        # 지난 스프린트 회고에서 "다음에 해 볼 것"으로 정한 것들. done이 None이면 아직 해 봤는지 안 적었어요
        "tries_from_previous": [{"text": t["text"], "done": t.get("done")}
                                for t in (prev or {}).get("tries", [])],
    }


# ---------- 기록 검색 (RAG) ----------

def _check_optional_date(value, name):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except (AttributeError, ValueError):
        raise ToolFailure(INVALID_INPUT, f"{name}는 YYYY-MM-DD 형식이어야 해요. (받은 값: {value})") from None


def search_records(query, k=SEARCH_K_DEFAULT, since=None, until=None, source_types=None):
    """팀 기록(회고 글, 댓글, 팀 회고, 코어타임, GitHub 토론)에서 query와 비슷한 조각 k개 (비슷한 순).
    since·until로 기간을, source_types로 원본 종류를 좁힐 수 있어요.
    범위 없이 찾을 때는 근거로 쓸 만하지 않은 조각(rag.search의 relevant가 False)을 빼요 (관련 없는 조각을 근거로 쓰지 않게).
    기간이나 종류로 범위를 좁히면 그 범위를 훑어보는 거라서 점수로 빼지 않아요
    (짧은 검색어는 점수가 낮게 나와서, 범위 안의 맞는 조각까지 빠질 수 있어요)."""
    query = query.strip() if isinstance(query, str) else ""
    if not query:
        raise ToolFailure(INVALID_INPUT, "찾을 내용(query)을 적어 주세요.")
    if len(query) > QUERY_MAX:
        raise ToolFailure(INVALID_INPUT, f"찾을 내용은 {QUERY_MAX}자 이내로 써 주세요.")
    if not SEARCH_K_MIN <= k <= SEARCH_K_MAX:
        raise ToolFailure(INVALID_INPUT, f"k는 {SEARCH_K_MIN}~{SEARCH_K_MAX} 사이여야 해요.")
    since = _check_optional_date(since, "since")
    until = _check_optional_date(until, "until")
    if since and until and since > until:
        raise ToolFailure(INVALID_INPUT, f"since({since})가 until({until})보다 늦어요.")
    source_types = list(dict.fromkeys(source_types or []))
    unknown = [t for t in source_types if t not in rag.SOURCE_LABELS]
    if unknown:
        raise ToolFailure(INVALID_INPUT, f"source_types는 {', '.join(rag.SOURCE_LABELS)} 중에서 골라 주세요. (받은 값: {unknown})")

    try:
        results = rag.search(query, k, since=since, until=until, source_types=source_types or None)
    except rag.RagError as e:
        raise ToolFailure(AI_UNAVAILABLE, str(e)) from None

    narrowed = bool(since or until or source_types)
    kept = results if narrowed else [r for r in results if r["relevant"]]
    if kept:
        note = "score는 질문과의 비슷한 정도(코사인 유사도), keyword는 질문 낱말이 조각에 들어 있는 정도(0~1)예요."
    elif results and not narrowed:
        note = (f"가장 비슷한 조각도 점수가 {results[0]['score']}로 기준({rag.MIN_SCORE})보다 낮고 "
                f"질문 낱말도 거의 없어서 뺐어요. 관련 기록이 부족해요. "
                "검색어에 낱말을 덧붙였다면 핵심 낱말만 짧게(예: '지각비 규칙') 한 번 더 찾아보고, "
                "그래도 없으면 지어내지 말고 기록에서 찾지 못했다고 답하세요.")
    else:
        note = "조건에 맞는 기록이 없어요."
    base = _base_url()
    return {
        "query": query,
        "filters": {k_: v for k_, v in {"since": since, "until": until, "source_types": source_types}.items() if v},
        "enough": bool(kept),
        "results": [{"rank": i, "type": r["label"], "date": r["date"], "score": r["score"], "keyword": r["keyword"],
                     "url": _absolute_url(base, r["url"]), "text": r["text"]}
                    for i, r in enumerate(kept, 1)],
        "note": note,
    }


# ---------- 게시판 (회고 글) ----------

def _base_url():
    return os.getenv(BASE_URL_ENV, DEFAULT_BASE_URL).rstrip("/")


def _absolute_url(base, url):
    """감자밭 주소(/posts/..)에는 base를 붙이고, GitHub 토론처럼 이미 완전한 주소는 그대로 둬요."""
    return url if url.startswith(("http://", "https://")) else base + url


def _post_url(post_oid):
    return f"{_base_url()}/posts/{post_oid}"


def _check_draft(title, content):
    """글 초안(제목, 본문)을 검사해요. 제목은 비어도 돼요."""
    title = title.strip() if isinstance(title, str) else ""
    content = content.strip() if isinstance(content, str) else ""
    if not content:
        raise ToolFailure(INVALID_INPUT, "글 본문(content)을 적어 주세요.")
    if len(title) > posts_service.TITLE_MAX:
        raise ToolFailure(INVALID_INPUT, f"제목은 {posts_service.TITLE_MAX}자 이내여야 해요.")
    if len(content) > posts_service.CONTENT_MAX:
        raise ToolFailure(INVALID_INPUT, f"본문은 {posts_service.CONTENT_MAX}자 이내여야 해요.")
    return title, content


def _similar_posts(title, content):
    """초안과 비슷한 글 [(글 문서, 점수)]. 키가 없거나 API가 실패하면 AI_UNAVAILABLE."""
    try:
        ranked = rag.similar_posts(title, content, SIMILAR_POSTS_K)
    except rag.RagError as e:
        raise ToolFailure(AI_UNAVAILABLE, str(e)) from None
    posts = posts_repo.get_many(oid for oid, _ in ranked)
    return [(posts[oid], score) for oid, score in ranked if oid in posts]


def _post_brief(post, score=None):
    brief = {
        "post_id": str(post["_id"]),
        "title": post.get("title", ""),
        "author": _member_name(post.get("author_id")),
        "date": rag._local_date(post.get("created_at")),
        "tags": post.get("tags") or [],
        "url": _post_url(post["_id"]),
        "preview": post.get("content", "")[:PREVIEW_LENGTH],
    }
    if score is not None:
        brief["score"] = score
    return brief


def get_post(post_id):
    """회고 글 하나의 본문과 댓글."""
    post_id = post_id.strip() if isinstance(post_id, str) else ""
    if not re.fullmatch(r"[0-9a-f]{24}", post_id):
        raise ToolFailure(INVALID_INPUT, "post_id는 24자리 글 id예요. 글 링크(/posts/<id>)의 마지막 부분이에요.")
    post = posts_repo.get(to_object_id(post_id))
    if post is None:
        raise ToolFailure(NOT_FOUND, f"{post_id} 글이 없어요. 지워졌을 수 있어요.")

    sprint = sprints_repo.get(post["sprint_id"]) if post.get("sprint_id") else None
    comments = posts_repo.list_comments(post["_id"])
    return {
        "post_id": post_id,
        "title": post.get("title", ""),
        "author": _member_name(post.get("author_id")),
        "date": rag._local_date(post.get("created_at")),
        "sprint_period": rag.sprint_period(sprint),
        "tags": post.get("tags") or [],
        "url": _post_url(post["_id"]),
        "content": post.get("content", ""),
        "comments": [{"author": _member_name(c.get("author_id")), "date": rag._local_date(c.get("created_at")),
                      "content": c.get("content", "")} for c in comments],
    }


def detect_duplicate(title, content):
    """초안과 비슷한 기존 회고 글과, 점수로 본 중복 판단."""
    title, content = _check_draft(title, content)
    similar = _similar_posts(title, content)
    top = similar[0][1] if similar else 0.0
    if top >= SAME_SCORE:
        verdict = "same"
        verdict_text = "거의 같은 내용의 글이 있어요. 새 글보다 그 글에 댓글로 남기는 게 나을 수 있어요."
    elif top >= SIMILAR_SCORE:
        verdict = "similar"
        verdict_text = "비슷한 주제의 글이 있어요. 내용을 보고 새 글로 쓸지 정해 보세요."
    else:
        verdict = "new"
        verdict_text = "비슷한 글이 없어요. 새 주제예요."
    return {
        "verdict": verdict,
        "verdict_text": verdict_text,
        "top_score": top,
        "thresholds": {"same": SAME_SCORE, "similar": SIMILAR_SCORE},
        "similar_posts": [_post_brief(post, score) for post, score in similar],
        "note": "score는 초안과 글의 비슷한 정도(코사인 유사도)예요. 판단이 애매하면 get_post로 글을 열어 확인하세요.",
    }


def suggest_tags(title, content):
    """초안에 붙일 태그 후보: 비슷한 글들이 쓴 태그와 팀이 자주 쓰는 태그."""
    title, content = _check_draft(title, content)
    note = "비슷한 글의 태그를 먼저 보고, 맞는 게 없으면 새 태그를 만들어도 돼요."
    from_similar = Counter()
    try:
        for post, _ in _similar_posts(title, content):
            from_similar.update(post.get("tags") or [])
    except ToolFailure:  # 임베딩을 못 해도 자주 쓰는 태그는 줄 수 있어요
        note = "비슷한 글을 찾지 못해서(OpenAI 키 또는 API 문제) 자주 쓰는 태그만 줘요."
    return {
        "from_similar_posts": [{"tag": t, "count": n} for t, n in from_similar.most_common(10)],
        "popular": posts_repo.tag_counts(15),
        "rule": f"태그는 {posts_service.TAGS_MAX}개까지, 하나에 {posts_service.TAG_LENGTH_MAX}자 이내, # 없이 써요.",
        "note": note,
    }
