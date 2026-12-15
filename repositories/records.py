"""개인 기록(daily_records) 컬렉션. 팀원 한 명의 하루당 문서 하나예요.

MCP로 할 일만 더한 날은 energy가 없어요. 목록(list_*)에서는 에너지를 남긴 기록만 돌려줘요."""
from db import get_db, now_utc


HAS_ENERGY = {"energy": {"$ne": None}}  # energy가 없거나 None인 문서는 빼요


def list_by_date(date_str):
    return list(get_db().daily_records.find({"date": date_str, **HAS_ENERGY}))


def list_by_member(member_oid, limit):
    """한 팀원의 최근 기록 (최신순)."""
    return list(get_db().daily_records.find({"member_id": member_oid, **HAS_ENERGY}).sort("date", -1).limit(limit))


def get(member_oid, date_str):
    return get_db().daily_records.find_one({"member_id": member_oid, "date": date_str})


def upsert(member_oid, date_str, fields):
    """그날 기록이 없으면 만들고, 있으면 고쳐요."""
    now = now_utc()
    get_db().daily_records.update_one(
        {"member_id": member_oid, "date": date_str},
        {"$set": {**fields, "updated_at": now}, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )


def push_todo(member_oid, date_str, todo):
    """할 일을 목록 끝에 더해요. 그날 기록이 없으면 할 일만 있는 기록을 만들어요."""
    now = now_utc()
    get_db().daily_records.update_one(
        {"member_id": member_oid, "date": date_str},
        {"$push": {"todos": todo}, "$set": {"updated_at": now}, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )


def set_todo_done_if_text(member_oid, date_str, index, text, done):
    """index번째(0부터) 할 일의 텍스트가 text일 때만 done을 바꿔요. 바꿨으면 True."""
    result = get_db().daily_records.update_one(
        {"member_id": member_oid, "date": date_str, f"todos.{index}.text": text},
        {"$set": {f"todos.{index}.done": done, "updated_at": now_utc()}},
    )
    return result.matched_count > 0
