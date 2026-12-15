"""개인 기록(에너지, 오늘의 한마디, 할 일) 규칙. 웹 화면(routes/records.py)과 MCP tool(services/tools.py)이 함께 써요.

- "기록한 날"은 에너지를 남긴 날이에요. MCP로 할 일만 더한 날은 에너지가 없고,
  웹에서 에너지를 골라 저장해야 기록이 완성돼요 (그전까지 감자밭에서는 "아직 기록 전"으로 보여요).
"""
from repositories import records as records_repo

ENERGY_MIN, ENERGY_MAX = 1, 5
MESSAGE_MAX = 100
TODO_TEXT_MAX = 100
TODO_COUNT_MAX = 30


class TodoListFullError(Exception):
    """할 일이 이미 TODO_COUNT_MAX개일 때."""


def check_todo_text(value):
    """할 일 텍스트를 검사해요. (앞뒤 공백을 지운 텍스트, 오류 메시지)를 돌려줘요."""
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        return None, "할 일 내용을 적어 주세요."
    if len(text) > TODO_TEXT_MAX:
        return None, f"할 일은 {TODO_TEXT_MAX}자 이내로 써 주세요."
    return text, None


def validate_record(data):
    """웹에서 저장하는 기록(에너지, 한마디, 할 일 목록)을 검사해요. (값, 오류 메시지)를 돌려줘요."""
    energy = data.get("energy")
    if isinstance(energy, bool) or not isinstance(energy, int) or not ENERGY_MIN <= energy <= ENERGY_MAX:
        return None, "에너지를 1~5 중에서 골라 주세요."

    message = data.get("message") or ""
    if not isinstance(message, str):
        return None, "한마디는 글자여야 해요."
    message = message.strip()
    if len(message) > MESSAGE_MAX:
        return None, f"한마디는 {MESSAGE_MAX}자 이내로 써 주세요."

    todos = data.get("todos") or []
    if not isinstance(todos, list):
        return None, "할 일 목록 형식이 올바르지 않아요."
    if len(todos) > TODO_COUNT_MAX:
        return None, f"할 일은 {TODO_COUNT_MAX}개까지 적을 수 있어요."
    clean_todos = []
    for todo in todos:
        if not isinstance(todo, dict):
            return None, "할 일 목록 형식이 올바르지 않아요."
        text, err = check_todo_text(todo.get("text"))
        if err:
            return None, err
        clean_todos.append({"text": text, "done": todo.get("done") is True})

    return {"energy": energy, "message": message, "todos": clean_todos}, None


def save_record(member_oid, date_str, fields):
    """웹에서 검사한 기록을 저장해요 (그날 기록이 없으면 만들어요)."""
    records_repo.upsert(member_oid, date_str, fields)


def todos_of(member_oid, date_str):
    record = records_repo.get(member_oid, date_str)
    return (record or {}).get("todos", [])


def add_todo(member_oid, date_str, text):
    """할 일을 목록 끝에 더하고 새 번호(1부터)를 돌려줘요. text는 check_todo_text를 거친 값이에요.
    이미 꽉 찼으면 TodoListFullError."""
    count = len(todos_of(member_oid, date_str))
    if count >= TODO_COUNT_MAX:
        raise TodoListFullError
    records_repo.push_todo(member_oid, date_str, {"text": text, "done": False})
    return count + 1


def set_todo_done(member_oid, date_str, number, text, done):
    """number번 할 일의 텍스트가 text와 같을 때만 완료 여부를 바꿔요. 바꿨으면 True.
    확인과 저장을 DB 쿼리 하나로 해서, 그사이 목록이 바뀌어도 엉뚱한 할 일을 고치지 않아요."""
    return records_repo.set_todo_done_if_text(member_oid, date_str, number - 1, text, done)
