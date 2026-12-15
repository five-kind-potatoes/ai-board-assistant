"""tool 호출 로그(tool_logs) 컬렉션. MCP tool이 불릴 때마다 하나씩 남겨요 (9단계 에이전트 로그도 여기에 이어서 남겨요)."""
from db import get_db, now_utc


def add(entry):
    """로그 하나를 남겨요. created_at은 여기서 붙여요."""
    get_db().tool_logs.insert_one({**entry, "created_at": now_utc()})


def list_recent(limit=20):
    """최근 로그 (최신순)."""
    return list(get_db().tool_logs.find().sort("created_at", -1).limit(limit))
