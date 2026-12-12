"""routes/에서 같이 쓰는 작은 도구들 (요청 검사, 오류 응답)."""
from datetime import date

from flask import jsonify, request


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


def parse_limit(default=30, maximum=100):
    """?limit= 값을 1~maximum 사이 숫자로. 숫자가 아니면 None."""
    try:
        return min(max(int(request.args.get("limit", default)), 1), maximum)
    except ValueError:
        return None
