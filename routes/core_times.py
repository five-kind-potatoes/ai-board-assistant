"""코어타임 API: 하루 하나의 시간과 주제."""
from flask import Blueprint, jsonify, request
from pymongo import DESCENDING

from db import get_db, serialize
from helpers import clean_text, error, find_member, now_utc, parse_date

bp = Blueprint("core_times", __name__, url_prefix="/api")

TOPIC_MAX = 100
NOTE_MAX = 1000
# 코어타임 시간: 오전 10:00 ~ 오후 11:00, 30분 단위
CORE_TIMES = [f"{h:02d}:{m}" for h in range(10, 24) for m in ("00", "30")][:-1]


@bp.get("/core-times")
def list_core_times():
    try:
        limit = min(max(int(request.args.get("limit", 30)), 1), 100)
    except ValueError:
        return error("limit은 숫자여야 해요.")
    items = get_db().core_times.find().sort("date", DESCENDING).limit(limit)
    return jsonify([serialize(c) for c in items])


@bp.get("/core-times/<date_str>")
def get_core_time(date_str):
    if not parse_date(date_str):
        return error("날짜는 YYYY-MM-DD 형식이어야 해요.")
    item = get_db().core_times.find_one({"date": date_str})
    if item is None:
        return jsonify({"date": date_str, "time": "", "topic": "", "note": "", "saved": False})
    return jsonify({**serialize(item), "saved": True})


@bp.put("/core-times/<date_str>")
def save_core_time(date_str):
    if not parse_date(date_str):
        return error("날짜는 YYYY-MM-DD 형식이어야 해요.")
    data = request.get_json(silent=True) or {}
    topic, note = clean_text(data.get("topic")), clean_text(data.get("note"))

    if not topic:
        return error("코어타임 주제를 입력해 주세요.")
    if len(topic) > TOPIC_MAX:
        return error(f"주제는 {TOPIC_MAX}자 이내로 써 주세요.")
    if len(note) > NOTE_MAX:
        return error(f"메모는 {NOTE_MAX}자 이내로 써 주세요.")

    # 코어타임 시간은 선택이에요
    time = data.get("time") if isinstance(data.get("time"), str) else ""
    if time and time not in CORE_TIMES:
        return error("시간은 오전 10:00 ~ 오후 11:00 사이에서 30분 단위로 골라 주세요.")

    member_oid = find_member(data.get("member_id"))
    if member_oid is None:
        return error("누가 저장하는지 '나는 OO'에서 골라 주세요.")

    now = now_utc()
    get_db().core_times.update_one(
        {"date": date_str},
        {"$set": {"time": time, "topic": topic, "note": note,
                  "updated_by": member_oid, "updated_at": now},
         "$setOnInsert": {"created_at": now}},
        upsert=True,
    )
    return get_core_time(date_str)
