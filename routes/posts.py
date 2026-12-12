"""회고 게시판 API: 개인 회고 글과 댓글."""
from flask import Blueprint, jsonify, request

from db import get_db, serialize, to_object_id
from helpers import clean_text, error, find_member, now_utc
from routes.sprints import current_sprint

bp = Blueprint("posts", __name__, url_prefix="/api")

TITLE_MAX = 100
CONTENT_MAX = 5000
COMMENT_MAX = 1000


def validate_post(data):
    title, content = clean_text(data.get("title")), clean_text(data.get("content"))
    if not title:
        return None, "제목을 입력해 주세요."
    if len(title) > TITLE_MAX:
        return None, f"제목은 {TITLE_MAX}자 이내로 써 주세요."
    if not content:
        return None, "내용을 입력해 주세요."
    if len(content) > CONTENT_MAX:
        return None, f"내용은 {CONTENT_MAX}자 이내로 써 주세요."
    return {"title": title, "content": content}, None


def load_own_post(post_id, member_id):
    """글을 찾고 작성자 본인인지 확인해요. (글, 오류 응답)을 돌려줘요."""
    oid = to_object_id(post_id)
    post = get_db().posts.find_one({"_id": oid}) if oid else None
    if post is None:
        return None, error("회고를 찾을 수 없어요.", 404)
    if to_object_id(member_id) != post["author_id"]:
        return None, error("내가 쓴 회고만 고치거나 지울 수 있어요.", 403)
    return post, None


# ---------- 회고 글 ----------

@bp.get("/posts")
def list_posts():
    match = {}
    author_id = request.args.get("author_id")
    if author_id:
        oid = to_object_id(author_id)
        if oid is None:
            return error("팀원을 찾을 수 없어요.", 404)
        match["author_id"] = oid

    pipeline = [
        {"$match": match},
        {"$sort": {"created_at": -1}},
        {"$lookup": {"from": "comments", "localField": "_id",
                     "foreignField": "post_id", "as": "comments"}},
        {"$addFields": {
            "comment_count": {"$size": "$comments"},
            "preview": {"$substrCP": ["$content", 0, 80]},  # 목록용 본문 미리보기
        }},
        {"$project": {"comments": 0, "content": 0}},
    ]
    return jsonify([serialize(p) for p in get_db().posts.aggregate(pipeline)])


@bp.post("/posts")
def create_post():
    data = request.get_json(silent=True) or {}
    author = find_member(data.get("author_id"))
    if author is None:
        return error("누가 쓰는지 '나는 OO'에서 골라 주세요.")
    post, message = validate_post(data)
    if message:
        return error(message)

    now = now_utc()
    sprint = current_sprint()  # 회고를 쓰는 날의 스프린트를 자동으로 붙여요
    post.update({"author_id": author, "sprint_id": sprint["_id"] if sprint else None,
                 "created_at": now, "updated_at": now})
    post["_id"] = get_db().posts.insert_one(post).inserted_id
    return jsonify(serialize(post)), 201


@bp.get("/posts/<post_id>")
def get_post(post_id):
    oid = to_object_id(post_id)
    post = get_db().posts.find_one({"_id": oid}) if oid else None
    if post is None:
        return error("회고를 찾을 수 없어요.", 404)
    comments = get_db().comments.find({"post_id": oid}).sort("created_at", 1)
    return jsonify({**serialize(post), "comments": [serialize(c) for c in comments]})


@bp.put("/posts/<post_id>")
def update_post(post_id):
    data = request.get_json(silent=True) or {}
    post, err = load_own_post(post_id, data.get("author_id"))
    if err:
        return err
    fields, message = validate_post(data)
    if message:
        return error(message)
    fields["updated_at"] = now_utc()
    get_db().posts.update_one({"_id": post["_id"]}, {"$set": fields})
    return get_post(post_id)


@bp.delete("/posts/<post_id>")
def delete_post(post_id):
    post, err = load_own_post(post_id, request.args.get("author_id"))
    if err:
        return err
    get_db().comments.delete_many({"post_id": post["_id"]})
    get_db().posts.delete_one({"_id": post["_id"]})
    return "", 204


# ---------- 댓글 ----------

@bp.post("/posts/<post_id>/comments")
def create_comment(post_id):
    oid = to_object_id(post_id)
    if oid is None or get_db().posts.count_documents({"_id": oid}, limit=1) == 0:
        return error("회고를 찾을 수 없어요.", 404)
    data = request.get_json(silent=True) or {}
    author = find_member(data.get("author_id"))
    if author is None:
        return error("누가 쓰는지 '나는 OO'에서 골라 주세요.")
    content = clean_text(data.get("content"))
    if not content:
        return error("댓글 내용을 입력해 주세요.")
    if len(content) > COMMENT_MAX:
        return error(f"댓글은 {COMMENT_MAX}자 이내로 써 주세요.")

    comment = {"post_id": oid, "author_id": author, "content": content, "created_at": now_utc()}
    comment["_id"] = get_db().comments.insert_one(comment).inserted_id
    return jsonify(serialize(comment)), 201


@bp.delete("/comments/<comment_id>")
def delete_comment(comment_id):
    oid = to_object_id(comment_id)
    comment = get_db().comments.find_one({"_id": oid}) if oid else None
    if comment is None:
        return error("댓글을 찾을 수 없어요.", 404)
    if to_object_id(request.args.get("author_id")) != comment["author_id"]:
        return error("내가 쓴 댓글만 지울 수 있어요.", 403)
    get_db().comments.delete_one({"_id": oid})
    return "", 204
