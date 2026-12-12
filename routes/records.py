"""개인 기록(오늘 기록하기) API: 에너지, 오늘의 한마디, 할 일."""
from flask import Blueprint, jsonify, request

from db import get_db, serialize
from helpers import error, find_member, now_utc, parse_date

bp = Blueprint("records", __name__, url_prefix="/api")

ENERGY_MIN, ENERGY_MAX = 1, 5
MESSAGE_MAX = 100
TODO_TEXT_MAX = 100
TODO_COUNT_MAX = 30


def validate_record(data):
    """에너지, 한마디, 할 일 목록을 검사해요. (값, 오류 메시지)를 돌려줘요."""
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
        text = todo.get("text")
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            return None, "내용이 빈 할 일이 있어요."
        if len(text) > TODO_TEXT_MAX:
            return None, f"할 일은 {TODO_TEXT_MAX}자 이내로 써 주세요."
        clean_todos.append({"text": text, "done": todo.get("done") is True})

    return {"energy": energy, "message": message, "todos": clean_todos}, None


def find_member_and_date(member_id, date_str):
    """주소의 팀원 id와 날짜를 검사해요. (ObjectId, 오류 응답)을 돌려줘요."""
    oid = find_member(member_id)
    if oid is None:
        return None, error("팀원을 찾을 수 없어요.", 404)
    if not parse_date(date_str):
        return None, error("날짜는 YYYY-MM-DD 형식이어야 해요.")
    return oid, None


@bp.get("/records")
def list_records():
    date_str = request.args.get("date", "")
    if not parse_date(date_str):
        return error("날짜는 YYYY-MM-DD 형식이어야 해요.")
    records = get_db().daily_records.find({"date": date_str})
    return jsonify([serialize(r) for r in records])


@bp.get("/members/<member_id>/records")
def list_member_records(member_id):
    """한 팀원의 최근 기록 (최신순)."""
    oid = find_member(member_id)
    if oid is None:
        return error("팀원을 찾을 수 없어요.", 404)
    try:
        limit = min(max(int(request.args.get("limit", 30)), 1), 100)
    except ValueError:
        return error("limit은 숫자여야 해요.")
    records = get_db().daily_records.find({"member_id": oid}).sort("date", -1).limit(limit)
    return jsonify([serialize(r) for r in records])


@bp.get("/records/<member_id>/<date_str>")
def get_record(member_id, date_str):
    oid, err = find_member_and_date(member_id, date_str)
    if err:
        return err
    record = get_db().daily_records.find_one({"member_id": oid, "date": date_str})
    if record is None:
        # 아직 기록이 없으면 빈 기록을 돌려줘요 (saved: false)
        return jsonify({"member_id": member_id, "date": date_str, "energy": None,
                        "message": "", "todos": [], "saved": False})
    return jsonify({**serialize(record), "saved": True})


@bp.put("/records/<member_id>/<date_str>")
def save_record(member_id, date_str):
    oid, err = find_member_and_date(member_id, date_str)
    if err:
        return err
    record, message = validate_record(request.get_json(silent=True) or {})
    if message:
        return error(message)

    now = now_utc()
    get_db().daily_records.update_one(
        {"member_id": oid, "date": date_str},
        {"$set": {**record, "updated_at": now}, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )
    return get_record(member_id, date_str)
