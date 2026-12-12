"""프로젝트 정보(project) 컬렉션. 문서는 _id "main" 하나뿐이에요."""
from db import get_db

PROJECT_ID = "main"


def get():
    """프로젝트 정보 (없으면 빈 dict). _id는 빼고 돌려줘요."""
    project = get_db().project.find_one({"_id": PROJECT_ID}) or {}
    project.pop("_id", None)
    return project


def save(fields):
    get_db().project.update_one({"_id": PROJECT_ID}, {"$set": fields}, upsert=True)
