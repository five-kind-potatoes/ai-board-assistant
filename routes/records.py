"""개인 기록(오늘 기록하기) API: 에너지, 오늘의 한마디, 할 일."""
from flask import Blueprint, jsonify, request

from auth import current_member_id
from db import serialize
from helpers import error, parse_date, parse_limit
from repositories import members as members_repo
from repositories import records as records_repo
from services import records as records_service

bp = Blueprint("records", __name__, url_prefix="/api")

def find_member_and_date(member_id, date_str):
    """주소의 팀원 id와 날짜를 검사해요. (ObjectId, 오류 응답)을 돌려줘요."""
    oid = members_repo.find_id(member_id)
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
    return jsonify([serialize(r) for r in records_repo.list_by_date(date_str)])


@bp.get("/members/<member_id>/records")
def list_member_records(member_id):
    """한 팀원의 최근 기록 (최신순)."""
    oid = members_repo.find_id(member_id)
    if oid is None:
        return error("팀원을 찾을 수 없어요.", 404)
    limit = parse_limit()
    if limit is None:
        return error("limit은 숫자여야 해요.")
    return jsonify([serialize(r) for r in records_repo.list_by_member(oid, limit)])


@bp.get("/records/<member_id>/<date_str>")
def get_record(member_id, date_str):
    oid, err = find_member_and_date(member_id, date_str)
    if err:
        return err
    record = records_repo.get(oid, date_str)
    if record is None:
        # 아직 기록이 없으면 빈 기록을 돌려줘요 (saved: false)
        return jsonify({"member_id": member_id, "date": date_str, "energy": None,
                        "message": "", "todos": [], "saved": False})
    # 할 일만 있고 에너지가 없으면(MCP로 할 일만 더한 날) 아직 저장 전으로 보여 줘요
    return jsonify({**serialize(record), "energy": record.get("energy"), "message": record.get("message", ""),
                    "saved": record.get("energy") is not None})


@bp.put("/records/<member_id>/<date_str>")
def save_record(member_id, date_str):
    oid, err = find_member_and_date(member_id, date_str)
    if err:
        return err
    if oid != current_member_id():
        return error("내 기록만 저장할 수 있어요.", 403)
    fields, message = records_service.validate_record(request.get_json(silent=True) or {})
    if message:
        return error(message)
    records_service.save_record(oid, date_str, fields)
    return get_record(member_id, date_str)
