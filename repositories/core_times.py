"""코어타임(core_times) 컬렉션. 하루에 문서 하나예요."""
from pymongo import DESCENDING

from db import get_db, now_utc


def list_recent(limit):
    return list(get_db().core_times.find().sort("date", DESCENDING).limit(limit))


def list_all():
    return list(get_db().core_times.find())


def get(date_str):
    return get_db().core_times.find_one({"date": date_str})


def upsert(date_str, fields, updated_by):
    """그날 코어타임이 없으면 만들고, 있으면 고쳐요. 마지막으로 고친 사람을 남겨요."""
    now = now_utc()
    get_db().core_times.update_one(
        {"date": date_str},
        {"$set": {**fields, "updated_by": updated_by, "updated_at": now},
         "$setOnInsert": {"created_at": now}},
        upsert=True,
    )
