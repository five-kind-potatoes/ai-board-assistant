"""스프린트 API: 목표, 기간, 역할, 팀 회고, Try 실천 체크.

스프린트 번호는 저장하지 않고 시작일 순서로 매겨요 (1, 2, 3…).
"""
from datetime import date

from flask import Blueprint, jsonify, request

from db import get_db, serialize, to_object_id
from helpers import clean_text, error, find_member, now_utc, parse_date

bp = Blueprint("sprints", __name__, url_prefix="/api")

GOAL_MAX = 200
ROLE_MAX = 30
RETRO_ITEM_MAX = 200
RETRO_ITEMS_MAX = 20


def numbered(sprint):
    """스프린트에 번호(시작일 순서)를 붙여서 JSON으로 바꿔요."""
    earlier = get_db().sprints.count_documents({"start_date": {"$lt": sprint["start_date"]}})
    return {**serialize(sprint), "number": earlier + 1}


def current_sprint():
    """오늘 날짜가 기간에 들어가는 스프린트 (없으면 None)."""
    today = date.today().isoformat()
    return get_db().sprints.find_one({"start_date": {"$lte": today}, "end_date": {"$gte": today}})


def find_sprint(sprint_id):
    oid = to_object_id(sprint_id)
    return get_db().sprints.find_one({"_id": oid}) if oid else None


def validate_sprint(data, exclude_id=None):
    """목표, 기간, 역할을 검사해요. (값, 오류 메시지)를 돌려줘요."""
    goal = clean_text(data.get("goal"))
    if not goal:
        return None, "스프린트 목표를 입력해 주세요."
    if len(goal) > GOAL_MAX:
        return None, f"목표는 {GOAL_MAX}자 이내로 써 주세요."

    start, end = data.get("start_date"), data.get("end_date")
    if not parse_date(start) or not parse_date(end):
        return None, "시작일과 종료일을 골라 주세요."
    if end < start:  # YYYY-MM-DD는 글자 순서와 날짜 순서가 같아요
        return None, "종료일은 시작일과 같거나 뒤여야 해요."

    overlap = {"start_date": {"$lte": end}, "end_date": {"$gte": start}}
    if exclude_id is not None:
        overlap["_id"] = {"$ne": exclude_id}
    other = get_db().sprints.find_one(overlap)
    if other:
        return None, f"다른 스프린트({other['start_date']} ~ {other['end_date']})와 기간이 겹쳐요."

    roles = []
    for item in data.get("roles") or []:
        if not isinstance(item, dict):
            return None, "역할 형식이 올바르지 않아요."
        role = clean_text(item.get("role"))
        if not role:
            continue  # 역할을 비워 둔 팀원은 저장하지 않아요
        if len(role) > ROLE_MAX:
            return None, f"역할은 {ROLE_MAX}자 이내로 써 주세요."
        member = find_member(item.get("member_id"))
        if member is None:
            return None, "역할에 없는 팀원이 있어요."
        roles.append({"member_id": member, "role": role})

    return {"goal": goal, "start_date": start, "end_date": end, "roles": roles}, None


def clean_items(values, label):
    """회고 항목 목록(글자 배열)을 검사하고 빈 줄을 빼요."""
    if not isinstance(values, list):
        return None, f"{label} 형식이 올바르지 않아요."
    items = [clean_text(v) for v in values]
    items = [v for v in items if v]
    if len(items) > RETRO_ITEMS_MAX:
        return None, f"{label}는 {RETRO_ITEMS_MAX}개까지 적을 수 있어요."
    if any(len(v) > RETRO_ITEM_MAX for v in items):
        return None, f"{label} 한 줄은 {RETRO_ITEM_MAX}자 이내로 써 주세요."
    return items, None


# ---------- 스프린트 ----------

@bp.get("/sprints")
def list_sprints():
    sprints = get_db().sprints.find().sort("start_date", 1)
    return jsonify([{**serialize(s), "number": i + 1} for i, s in enumerate(sprints)])


@bp.get("/sprints/current")
def get_current_sprint():
    sprint = current_sprint()
    return jsonify(numbered(sprint) if sprint else None)


@bp.post("/sprints")
def create_sprint():
    sprint, message = validate_sprint(request.get_json(silent=True) or {})
    if message:
        return error(message)
    now = now_utc()
    sprint.update({"retro": {"keep": [], "problem": []}, "tries": [],
                   "created_at": now, "updated_at": now})
    sprint["_id"] = get_db().sprints.insert_one(sprint).inserted_id
    return jsonify(numbered(sprint)), 201


@bp.put("/sprints/<sprint_id>")
def update_sprint(sprint_id):
    sprint = find_sprint(sprint_id)
    if sprint is None:
        return error("스프린트를 찾을 수 없어요.", 404)
    fields, message = validate_sprint(request.get_json(silent=True) or {}, exclude_id=sprint["_id"])
    if message:
        return error(message)
    fields["updated_at"] = now_utc()
    get_db().sprints.update_one({"_id": sprint["_id"]}, {"$set": fields})
    return jsonify(numbered(find_sprint(sprint_id)))


@bp.delete("/sprints/<sprint_id>")
def delete_sprint(sprint_id):
    sprint = find_sprint(sprint_id)
    if sprint is None:
        return error("스프린트를 찾을 수 없어요.", 404)
    # 글은 남기고 스프린트 연결만 풀어요
    get_db().posts.update_many({"sprint_id": sprint["_id"]}, {"$set": {"sprint_id": None}})
    get_db().sprints.delete_one({"_id": sprint["_id"]})
    return "", 204


# ---------- 팀 회고, Try ----------

@bp.put("/sprints/<sprint_id>/retro")
def update_retro(sprint_id):
    sprint = find_sprint(sprint_id)
    if sprint is None:
        return error("스프린트를 찾을 수 없어요.", 404)
    data = request.get_json(silent=True) or {}

    keep, message = clean_items(data.get("keep") or [], "Keep")
    if message:
        return error(message)
    problem, message = clean_items(data.get("problem") or [], "Problem")
    if message:
        return error(message)
    try_texts, message = clean_items(data.get("tries") or [], "Try")
    if message:
        return error(message)

    # 내용이 같은 Try는 실천 체크를 그대로 이어받아요
    old_done = {t["text"]: t.get("done") for t in sprint.get("tries", [])}
    tries = [{"text": text, "done": old_done.get(text)} for text in try_texts]

    now = now_utc()
    get_db().sprints.update_one({"_id": sprint["_id"]}, {"$set": {
        "retro": {"keep": keep, "problem": problem, "updated_at": now},
        "tries": tries,
        "updated_at": now,
    }})
    return jsonify(numbered(find_sprint(sprint_id)))


@bp.put("/sprints/<sprint_id>/tries/<int:index>")
def check_try(sprint_id, index):
    sprint = find_sprint(sprint_id)
    if sprint is None:
        return error("스프린트를 찾을 수 없어요.", 404)
    data = request.get_json(silent=True) or {}
    done = data.get("done")
    if done not in (True, False, None):
        return error("실천 여부는 했어요 / 못 했어요 / 아직 중 하나여야 해요.")

    tries = sprint.get("tries", [])
    # 그사이 누가 회고를 고쳤으면 번호가 다른 Try를 가리킬 수 있어서 내용까지 확인해요
    if not 0 <= index < len(tries) or tries[index]["text"] != data.get("text"):
        return error("회고 내용이 바뀌었어요. 새로고침한 뒤 다시 체크해 주세요.", 409)

    get_db().sprints.update_one({"_id": sprint["_id"]}, {"$set": {f"tries.{index}.done": done}})
    return jsonify(numbered(find_sprint(sprint_id)))
