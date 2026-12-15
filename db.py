"""MongoDB 연결과 공통 헬퍼."""
import os
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import MongoClient

_client = None

# 처음 실행할 때 넣어 둘 팀원 (설정 화면에서 바꿀 수 있어요)
DEFAULT_MEMBERS = [
    {"name": "Hailey", "color": "#E8B86D"},
    {"name": "Lee", "color": "#C8A165"},
    {"name": "Brian", "color": "#D9A066"},
    {"name": "Jay", "color": "#B88A57"},
    {"name": "Ron", "color": "#E3C28A"},
]


def get_db():
    """앱 전체에서 MongoClient 하나를 같이 써요."""
    global _client
    if _client is None:
        _client = MongoClient(
            os.getenv("MONGO_URI", "mongodb://localhost:27017"),
            serverSelectionTimeoutMS=3000,
            tz_aware=True,  # 시간을 UTC 시간대 정보와 함께 읽어요
        )
    return _client[os.getenv("MONGO_DB", "potato_field")]


def init_db():
    """인덱스를 만들고, 팀원이 없으면 기본 팀원을 넣어요."""
    db = get_db()
    db.members.create_index("name", unique=True)
    db.daily_records.create_index([("member_id", 1), ("date", 1)], unique=True)
    db.daily_records.create_index("date")
    db.core_times.create_index("date", unique=True)
    db.posts.create_index([("created_at", -1)])
    db.posts.create_index("author_id")
    db.comments.create_index([("post_id", 1), ("created_at", 1)])
    db.sprints.create_index("start_date")
    db.chunks.create_index([("source_type", 1), ("source_id", 1)])
    db.chunks.create_index("post_id")
    db.tool_logs.create_index([("created_at", -1)])
    if db.members.count_documents({}) == 0:
        db.members.insert_many([dict(m) for m in DEFAULT_MEMBERS])


def now_utc():
    """저장할 때 쓰는 현재 시간 (UTC)."""
    return datetime.now(timezone.utc)


def to_object_id(value):
    """문자열 id를 ObjectId로 바꿔요. 잘못된 값이면 None."""
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def _to_json_value(value):
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_to_json_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_json_value(v) for k, v in value.items()}
    return value


def serialize(doc):
    """MongoDB 문서를 JSON으로 보낼 수 있게 바꿔요.
    _id는 문자열 id로, ObjectId와 datetime은 문자열로 바꿔요."""
    if doc is None:
        return None
    doc = dict(doc)
    if "_id" in doc:
        doc["id"] = doc.pop("_id")
    return _to_json_value(doc)
