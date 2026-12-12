"""스프린트 API: 목표, 기간, 역할, 팀 회고, Try 실천 체크."""
from flask import Blueprint, jsonify, request

from db import serialize
from helpers import clean_text, error, parse_date
from repositories import members as members_repo
from repositories import sprints as sprints_repo
from services import sprints as sprints_service

bp = Blueprint("sprints", __name__, url_prefix="/api")

GOAL_MAX = 200
ROLE_MAX = 30
RETRO_ITEM_MAX = 200
RETRO_ITEMS_MAX = 20
NOTE_MAX = 1000


def validate_sprint(data, exclude_oid=None):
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
    other = sprints_repo.find_overlap(start, end, exclude_oid)
    if other:
        return None, f"다른 스프린트({other['start_date']} ~ {other['end_date']})와 기간이 겹쳐요."

    note = clean_text(data.get("note"))
    if len(note) > NOTE_MAX:
        return None, f"메모는 {NOTE_MAX}자 이내로 써 주세요."

    roles = []
    for item in data.get("roles") or []:
        if not isinstance(item, dict):
            return None, "역할 형식이 올바르지 않아요."
        role = clean_text(item.get("role"))
        if not role:
            continue  # 역할을 비워 둔 팀원은 저장하지 않아요
        if len(role) > ROLE_MAX:
            return None, f"역할은 {ROLE_MAX}자 이내로 써 주세요."
        member = members_repo.find_id(item.get("member_id"))
        if member is None:
            return None, "역할에 없는 팀원이 있어요."
        roles.append({"member_id": member, "role": role})

    return {"goal": goal, "start_date": start, "end_date": end, "note": note, "roles": roles}, None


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


def not_found():
    return error("스프린트를 찾을 수 없어요.", 404)


# ---------- 스프린트 ----------

@bp.get("/sprints")
def list_sprints():
    return jsonify([serialize(s) for s in sprints_repo.list_all()])


@bp.get("/sprints/current")
def get_current_sprint():
    sprint = sprints_repo.current()
    return jsonify(serialize(sprint) if sprint else None)


@bp.post("/sprints")
def create_sprint():
    fields, message = validate_sprint(request.get_json(silent=True) or {})
    if message:
        return error(message)
    return jsonify(serialize(sprints_service.create_sprint(fields))), 201


@bp.put("/sprints/<sprint_id>")
def update_sprint(sprint_id):
    sprint = sprints_repo.get(sprint_id)
    if sprint is None:
        return not_found()
    fields, message = validate_sprint(request.get_json(silent=True) or {}, exclude_oid=sprint["_id"])
    if message:
        return error(message)
    sprints_service.update_sprint(sprint, fields)
    return jsonify(serialize(sprints_repo.get(sprint_id)))


@bp.delete("/sprints/<sprint_id>")
def delete_sprint(sprint_id):
    sprint = sprints_repo.get(sprint_id)
    if sprint is None:
        return not_found()
    sprints_service.delete_sprint(sprint)
    return "", 204


# ---------- 팀 회고, Try ----------

@bp.put("/sprints/<sprint_id>/retro")
def update_retro(sprint_id):
    sprint = sprints_repo.get(sprint_id)
    if sprint is None:
        return not_found()
    data = request.get_json(silent=True) or {}

    keep, message = clean_items(data.get("keep") or [], "Keep")
    if message:
        return error(message)
    problem, message = clean_items(data.get("problem") or [], "Problem")
    if message:
        return error(message)
    tries, message = clean_items(data.get("tries") or [], "Try")
    if message:
        return error(message)

    sprints_service.save_retro(sprint, keep, problem, tries)
    return jsonify(serialize(sprints_repo.get(sprint_id)))


@bp.put("/sprints/<sprint_id>/tries/<int:index>")
def check_try(sprint_id, index):
    sprint = sprints_repo.get(sprint_id)
    if sprint is None:
        return not_found()
    data = request.get_json(silent=True) or {}
    done = data.get("done")
    if done not in (True, False, None):
        return error("실천 여부는 했어요 / 못 했어요 / 아직 중 하나여야 해요.")
    try:
        sprints_service.check_try(sprint, index, data.get("text"), done)
    except sprints_service.TryChangedError:
        return error("회고 내용이 바뀌었어요. 새로고침한 뒤 다시 체크해 주세요.", 409)
    return jsonify(serialize(sprints_repo.get(sprint_id)))
