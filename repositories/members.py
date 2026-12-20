"""팀원(members) 컬렉션."""
from pymongo.errors import DuplicateKeyError

from db import get_db, to_object_id


class DuplicateNameError(Exception):
    """이미 있는 이름으로 저장하려 할 때."""


def find_id(member_id):
    """팀원 id가 실제로 있는 팀원이면 ObjectId, 아니면 None."""
    oid = to_object_id(member_id)
    if oid is None or get_db().members.count_documents({"_id": oid}, limit=1) == 0:
        return None
    return oid


def get(oid):
    return get_db().members.find_one({"_id": oid})


def find_by_name(name):
    """이름으로 팀원 찾기 (이름은 겹치지 않아요). 없으면 None."""
    return get_db().members.find_one({"name": name})


def find_by_email(email):
    """구글 로그인 이메일(소문자)로 팀원 찾기. 없으면 None."""
    return get_db().members.find_one({"email": email})


def list_all():
    return list(get_db().members.find().sort("_id", 1))


def create(fields):
    """팀원을 만들고 _id가 붙은 문서를 돌려줘요."""
    doc = dict(fields)
    try:
        doc["_id"] = get_db().members.insert_one(doc).inserted_id
    except DuplicateKeyError:
        raise DuplicateNameError from None
    return doc


def update(oid, fields):
    """고쳤으면 True, 그런 팀원이 없으면 False."""
    try:
        return get_db().members.update_one({"_id": oid}, {"$set": fields}).matched_count > 0
    except DuplicateKeyError:
        raise DuplicateNameError from None


def delete(oid):
    """지웠으면 True, 그런 팀원이 없으면 False."""
    return get_db().members.delete_one({"_id": oid}).deleted_count > 0
