"""RAG 조각(chunks) 컬렉션.

조각 하나는 원본(글, 댓글, 팀 회고, 코어타임, GitHub 토론) 하나의 일부예요. 원본 하나가 여러 조각이 될 수 있어요.
임베딩에 실패한 조각은 embedding이 None이에요.
"""
from db import get_db


def replace_source(source_type, source_id, docs):
    """한 원본의 조각을 모두 지우고 새 조각으로 바꿔요."""
    db = get_db()
    db.chunks.delete_many({"source_type": source_type, "source_id": source_id})
    if docs:
        db.chunks.insert_many(docs)


def delete_source(source_type, source_id):
    get_db().chunks.delete_many({"source_type": source_type, "source_id": source_id})


def delete_by_post(post_oid):
    """글 하나에 딸린 조각(글 조각과 그 글의 댓글 조각)을 모두 지워요."""
    get_db().chunks.delete_many({"post_id": post_oid})


def insert_many(docs):
    if docs:
        get_db().chunks.insert_many(docs)


def delete_all(keep_types=None):
    """조각을 모두 지워요. keep_types에 적은 종류는 남겨요."""
    get_db().chunks.delete_many({"source_type": {"$nin": list(keep_types)}} if keep_types else {})


def source_versions(source_type):
    """그 종류의 원본별 버전 {source_id: source_version}. 바뀐 원본만 다시 만들 때 써요 (GitHub 토론)."""
    return {row["_id"]: row["version"] for row in get_db().chunks.aggregate([
        {"$match": {"source_type": source_type}},
        {"$group": {"_id": "$source_id", "version": {"$first": "$source_version"}}},
    ])}


def list_without_embedding():
    """임베딩이 없는 조각 (실패했거나 키가 없을 때 만든 조각)."""
    return list(get_db().chunks.find({"embedding": None}))


def list_with_embedding(source_types=None, since=None, until=None):
    """검색할 수 있는 조각 (임베딩이 있는 조각). source_types를 주면 그 종류만,
    since·until('YYYY-MM-DD')을 주면 그 기간(양 끝 포함)의 조각만. date가 문자열이라 글자 순서로 비교해도 맞아요."""
    query = {"embedding": {"$ne": None}}
    if source_types:
        query["source_type"] = {"$in": list(source_types)}
    if since or until:
        query["date"] = {**({"$gte": since} if since else {}), **({"$lte": until} if until else {})}
    return list(get_db().chunks.find(query, {"created_at": 0}))


def set_embedding(chunk_oid, embedding):
    get_db().chunks.update_one({"_id": chunk_oid}, {"$set": {"embedding": embedding}})


def list_by_source(source_type, source_id):
    return list(get_db().chunks.find(
        {"source_type": source_type, "source_id": source_id}).sort("seq", 1))


def stats():
    """원본 종류별 조각 수와, 그중 임베딩이 없는 조각 수."""
    pipeline = [{"$group": {
        "_id": "$source_type",
        "chunks": {"$sum": 1},
        "no_embedding": {"$sum": {"$cond": [{"$eq": ["$embedding", None]}, 1, 0]}},
    }}]
    return {row["_id"]: {"chunks": row["chunks"], "no_embedding": row["no_embedding"]}
            for row in get_db().chunks.aggregate(pipeline)}
