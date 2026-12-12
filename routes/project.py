"""프로젝트 정보와 팀원 API."""
import re
from datetime import date

from flask import Blueprint, jsonify, request
from pymongo.errors import DuplicateKeyError

from db import get_db, serialize, to_object_id
from helpers import error, parse_date

bp = Blueprint("project", __name__, url_prefix="/api")

COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
NAME_MAX = 20


# ---------- 프로젝트 ----------

@bp.get("/project")
def get_project():
    project = get_db().project.find_one({"_id": "main"}) or {}
    project.pop("_id", None)

    presentation = parse_date(project.get("presentation_date"))
    project["d_day"] = (presentation - date.today()).days if presentation else None
    return jsonify(project)


@bp.put("/project")
def update_project():
    data = request.get_json(silent=True) or {}
    topic = (data.get("topic") or "").strip()
    description = (data.get("description") or "").strip()
    start_date = data.get("start_date") or ""
    presentation_date = data.get("presentation_date") or ""

    if not topic:
        return error("프로젝트 주제를 입력해 주세요.")
    for label, value in (("시작일", start_date), ("발표일", presentation_date)):
        if value and not parse_date(value):
            return error(f"{label}은 YYYY-MM-DD 형식이어야 해요.")
    if start_date and presentation_date and parse_date(start_date) > parse_date(presentation_date):
        return error("발표일은 시작일보다 뒤여야 해요.")

    get_db().project.update_one(
        {"_id": "main"},
        {"$set": {
            "topic": topic,
            "description": description,
            "start_date": start_date,
            "presentation_date": presentation_date,
        }},
        upsert=True,
    )
    return get_project()


# ---------- 팀원 ----------

def validate_member(data):
    name = (data.get("name") or "").strip()
    color = (data.get("color") or "#C8A165").strip()
    if not name:
        return None, "이름을 입력해 주세요."
    if len(name) > NAME_MAX:
        return None, f"이름은 {NAME_MAX}자 이내로 입력해 주세요."
    if not COLOR_RE.match(color):
        return None, "색은 #RRGGBB 형식이어야 해요."
    return {"name": name, "color": color}, None


@bp.get("/members")
def list_members():
    members = get_db().members.find().sort("_id", 1)
    return jsonify([serialize(m) for m in members])


@bp.post("/members")
def create_member():
    member, message = validate_member(request.get_json(silent=True) or {})
    if message:
        return error(message)
    try:
        result = get_db().members.insert_one(member)
    except DuplicateKeyError:
        return error("이미 있는 이름이에요.", 409)
    member["_id"] = result.inserted_id
    return jsonify(serialize(member)), 201


@bp.put("/members/<member_id>")
def update_member(member_id):
    oid = to_object_id(member_id)
    if oid is None:
        return error("팀원을 찾을 수 없어요.", 404)
    member, message = validate_member(request.get_json(silent=True) or {})
    if message:
        return error(message)
    try:
        result = get_db().members.update_one({"_id": oid}, {"$set": member})
    except DuplicateKeyError:
        return error("이미 있는 이름이에요.", 409)
    if result.matched_count == 0:
        return error("팀원을 찾을 수 없어요.", 404)
    member["_id"] = oid
    return jsonify(serialize(member))


@bp.delete("/members/<member_id>")
def delete_member(member_id):
    oid = to_object_id(member_id)
    if oid is None or get_db().members.delete_one({"_id": oid}).deleted_count == 0:
        return error("팀원을 찾을 수 없어요.", 404)
    return "", 204
