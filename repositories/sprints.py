"""스프린트(sprints) 컬렉션.

번호는 저장하지 않고 시작일 순서로 매겨요. 이 파일의 함수들은 문서에 "number"를 붙여서 돌려줘요.
"""
from datetime import date

from db import get_db, now_utc, to_object_id


def with_number(sprint):
    """스프린트 문서에 번호(시작일 순서)를 붙여요."""
    if sprint is None:
        return None
    earlier = get_db().sprints.count_documents({"start_date": {"$lt": sprint["start_date"]}})
    return {**sprint, "number": earlier + 1}


def list_all():
    """모든 스프린트 (시작일 순, 번호 포함)."""
    sprints = get_db().sprints.find().sort("start_date", 1)
    return [{**s, "number": i + 1} for i, s in enumerate(sprints)]


def get(sprint_id):
    """스프린트 하나 (번호 포함). 없으면 None."""
    oid = to_object_id(sprint_id)
    return with_number(get_db().sprints.find_one({"_id": oid})) if oid else None


def current(today=None):
    """오늘 날짜가 기간에 들어가는 스프린트 (번호 포함). 없으면 None."""
    today = today or date.today().isoformat()
    return with_number(get_db().sprints.find_one(
        {"start_date": {"$lte": today}, "end_date": {"$gte": today}}))


def previous(sprint):
    """이 스프린트 바로 앞 스프린트 (번호 포함). 없으면 None."""
    found = get_db().sprints.find({"start_date": {"$lt": sprint["start_date"]}}).sort("start_date", -1).limit(1)
    return with_number(next(found, None))


def find_overlap(start, end, exclude_oid=None):
    """[start, end] 기간과 겹치는 다른 스프린트 (없으면 None)."""
    query = {"start_date": {"$lte": end}, "end_date": {"$gte": start}}
    if exclude_oid is not None:
        query["_id"] = {"$ne": exclude_oid}
    return get_db().sprints.find_one(query)


def create(fields):
    now = now_utc()
    doc = {**fields, "retro": {"keep": [], "problem": []}, "tries": [],
           "created_at": now, "updated_at": now}
    doc["_id"] = get_db().sprints.insert_one(doc).inserted_id
    return with_number(doc)


def update(sprint_oid, fields):
    get_db().sprints.update_one({"_id": sprint_oid}, {"$set": {**fields, "updated_at": now_utc()}})


def set_retro(sprint_oid, keep, problem, tries):
    now = now_utc()
    get_db().sprints.update_one({"_id": sprint_oid}, {"$set": {
        "retro": {"keep": keep, "problem": problem, "updated_at": now},
        "tries": tries,
        "updated_at": now,
    }})


def set_try_done(sprint_oid, index, done):
    get_db().sprints.update_one({"_id": sprint_oid}, {"$set": {f"tries.{index}.done": done}})


def delete(sprint_oid):
    get_db().sprints.delete_one({"_id": sprint_oid})
