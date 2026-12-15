"""회고 글(posts)과 댓글(comments) 컬렉션."""
from db import get_db, now_utc, to_object_id

PREVIEW_LENGTH = 80


# ---------- 글 ----------

def list_with_comment_counts(author_oid=None):
    """글 목록 (최신순). 본문 대신 미리보기(preview)와 댓글 수(comment_count)를 붙여요."""
    match = {"author_id": author_oid} if author_oid else {}
    pipeline = [
        {"$match": match},
        {"$sort": {"created_at": -1}},
        {"$lookup": {"from": "comments", "localField": "_id",
                     "foreignField": "post_id", "as": "comments"}},
        {"$addFields": {
            "comment_count": {"$size": "$comments"},
            "preview": {"$substrCP": ["$content", 0, PREVIEW_LENGTH]},
        }},
        {"$project": {"comments": 0, "content": 0}},
    ]
    return list(get_db().posts.aggregate(pipeline))


def list_all():
    """모든 글 (본문 포함). RAG 조각을 다시 만들 때 써요."""
    return list(get_db().posts.find())


def list_by_sprint(sprint_oid):
    return list(get_db().posts.find({"sprint_id": sprint_oid}))


def list_by_author(author_oid):
    return list(get_db().posts.find({"author_id": author_oid}))


def get(post_id):
    """글 하나 (문자열 id도 받아요). 없으면 None."""
    oid = to_object_id(post_id)
    return get_db().posts.find_one({"_id": oid}) if oid else None


def tag_counts(limit=20):
    """자주 쓴 태그 (많이 쓴 순). [{"tag", "count"}]"""
    pipeline = [
        {"$unwind": "$tags"},
        {"$group": {"_id": "$tags", "count": {"$sum": 1}}},
        {"$sort": {"count": -1, "_id": 1}},
        {"$limit": limit},
    ]
    return [{"tag": row["_id"], "count": row["count"]} for row in get_db().posts.aggregate(pipeline)]


def get_many(post_oids):
    """id 목록의 글들 ({id: 글})."""
    return {p["_id"]: p for p in get_db().posts.find({"_id": {"$in": list(post_oids)}})}


def exists(post_oid):
    return get_db().posts.count_documents({"_id": post_oid}, limit=1) > 0


def create(author_oid, sprint_oid, fields):
    now = now_utc()
    doc = {**fields, "author_id": author_oid, "sprint_id": sprint_oid,
           "created_at": now, "updated_at": now}
    doc["_id"] = get_db().posts.insert_one(doc).inserted_id
    return doc


def update(post_oid, fields):
    get_db().posts.update_one({"_id": post_oid}, {"$set": {**fields, "updated_at": now_utc()}})


def delete(post_oid):
    get_db().posts.delete_one({"_id": post_oid})


def unlink_sprint(sprint_oid):
    """이 스프린트에 연결된 글들의 연결을 풀어요 (글은 남아요)."""
    get_db().posts.update_many({"sprint_id": sprint_oid}, {"$set": {"sprint_id": None}})


# ---------- 댓글 ----------

def list_comments(post_oid):
    return list(get_db().comments.find({"post_id": post_oid}).sort("created_at", 1))


def list_all_comments():
    """모든 댓글. RAG 조각을 다시 만들 때 써요."""
    return list(get_db().comments.find())


def list_comments_by_author(author_oid):
    return list(get_db().comments.find({"author_id": author_oid}))


def get_comment(comment_id):
    oid = to_object_id(comment_id)
    return get_db().comments.find_one({"_id": oid}) if oid else None


def create_comment(post_oid, author_oid, content):
    doc = {"post_id": post_oid, "author_id": author_oid, "content": content, "created_at": now_utc()}
    doc["_id"] = get_db().comments.insert_one(doc).inserted_id
    return doc


def delete_comment(comment_oid):
    get_db().comments.delete_one({"_id": comment_oid})


def delete_comments_of(post_oid):
    get_db().comments.delete_many({"post_id": post_oid})
