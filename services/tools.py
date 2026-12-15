"""MCP tool의 내용: 감자밭 기능을 AI가 부를 수 있는 일 단위로 묶어요.

mcp_server.py는 여기 함수들을 tool로 등록하고, 호출마다 로그를 남기기만 해요. 화면(routes/)과 같은 services/, repositories/를 불러 써요.

- "나"는 서버를 켤 때 환경 변수 POTATO_MEMBER(팀원 이름)로 정해요. tool 입력으로 팀원을 받지 않아서
  남의 할 일은 보거나 고칠 수 없어요.
- 입력 타입(문자열, 숫자, 필수 값)은 SDK가 JSON Schema로 먼저 검사해요. 여기서는 값의 규칙
  (날짜 형식, 번호 범위, 텍스트 길이)을 검사하고, 실패하면 ToolFailure(코드, 안내 문장)를 내요.
- 쓰기 tool은 오늘 할 일만 고쳐요.
- search_records는 7단계 RAG 검색(rag.search)을 감싸요. 근거 링크는 POTATO_BASE_URL을 붙여 바로 열 수 있는 주소로 줘요.
- 결과는 JSON으로 보낼 수 있는 dict로 돌려줘요 (ObjectId, datetime 없이).
"""
import os
from datetime import date

from mcp.server.mcpserver.exceptions import ToolError

from repositories import members as members_repo
from repositories import sprints as sprints_repo
from services import rag
from services import records as records_service

MEMBER_ENV = "POTATO_MEMBER"
BASE_URL_ENV = "POTATO_BASE_URL"
DEFAULT_BASE_URL = "http://localhost:5001"  # app.py가 뜨는 주소

QUERY_MAX = 200
SEARCH_K_MIN, SEARCH_K_MAX, SEARCH_K_DEFAULT = 1, 10, rag.TOP_K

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

def search_records(query, k=SEARCH_K_DEFAULT):
    """팀 기록(회고 글, 댓글, 팀 회고, 코어타임)에서 query와 비슷한 조각 k개 (비슷한 순)."""
    query = query.strip() if isinstance(query, str) else ""
    if not query:
        raise ToolFailure(INVALID_INPUT, "찾을 내용(query)을 적어 주세요.")
    if len(query) > QUERY_MAX:
        raise ToolFailure(INVALID_INPUT, f"찾을 내용은 {QUERY_MAX}자 이내로 써 주세요.")
    if not SEARCH_K_MIN <= k <= SEARCH_K_MAX:
        raise ToolFailure(INVALID_INPUT, f"k는 {SEARCH_K_MIN}~{SEARCH_K_MAX} 사이여야 해요.")

    try:
        results = rag.search(query, k)
    except rag.RagError as e:
        raise ToolFailure(AI_UNAVAILABLE, str(e)) from None

    base = os.getenv(BASE_URL_ENV, DEFAULT_BASE_URL).rstrip("/")
    return {
        "query": query,
        "results": [{"rank": i, "type": r["label"], "date": r["date"], "score": r["score"],
                     "url": base + r["url"], "text": r["text"]}
                    for i, r in enumerate(results, 1)],
        "note": "score는 질문과의 비슷한 정도(코사인 유사도)예요. 결과가 질문과 관련 없어 보이면 기록에 없는 내용일 수 있어요.",
    }
