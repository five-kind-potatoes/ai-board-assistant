"""여러 API에서 같이 쓰는 작은 도구들."""
from datetime import date, datetime, timezone

from flask import jsonify

from db import get_db, to_object_id


def error(message, status=400):
    """{"error": 메시지} 형태의 오류 응답."""
    return jsonify({"error": message}), status


def parse_date(value):
    """'YYYY-MM-DD' 문자열이면 date, 아니면 None."""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def clean_text(value):
    """문자열이면 앞뒤 공백을 지우고, 아니면 빈 문자열."""
    return value.strip() if isinstance(value, str) else ""


def now_utc():
    return datetime.now(timezone.utc)


def find_member(member_id):
    """팀원 id가 실제로 있는 팀원이면 ObjectId, 아니면 None."""
    oid = to_object_id(member_id)
    if oid is None or get_db().members.count_documents({"_id": oid}, limit=1) == 0:
        return None
    return oid
