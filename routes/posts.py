"""회고 게시판 API: 개인 회고 글과 댓글."""
from flask import Blueprint, jsonify, request

from db import serialize, to_object_id
from helpers import clean_text, error
from repositories import members as members_repo
from repositories import posts as posts_repo
from services import posts as posts_service

bp = Blueprint("posts", __name__, url_prefix="/api")

COMMENT_MAX = 1000


def validate_post(data):
    title, content = clean_text(data.get("title")), clean_text(data.get("content"))
    if not title:
        return None, "제목을 입력해 주세요."
    if len(title) > posts_service.TITLE_MAX:
        return None, f"제목은 {posts_service.TITLE_MAX}자 이내로 써 주세요."
    if not content:
        return None, "내용을 입력해 주세요."
    if len(content) > posts_service.CONTENT_MAX:
        return None, f"내용은 {posts_service.CONTENT_MAX}자 이내로 써 주세요."
    tags, message = posts_service.clean_tags(data.get("tags"))
    if message:
        return None, message
    return {"title": title, "content": content, "tags": tags}, None


def load_own_post(post_id, member_id):
    """글을 찾고 작성자 본인인지 확인해요. (글, 오류 응답)을 돌려줘요."""
    post = posts_repo.get(post_id)
    if post is None:
        return None, error("회고를 찾을 수 없어요.", 404)
    if to_object_id(member_id) != post["author_id"]:
        return None, error("내가 쓴 회고만 고치거나 지울 수 있어요.", 403)
    return post, None


# ---------- 회고 글 ----------

@bp.get("/posts")
def list_posts():
    author_oid = None
    author_id = request.args.get("author_id")
    if author_id:
        author_oid = to_object_id(author_id)
        if author_oid is None:
            return error("팀원을 찾을 수 없어요.", 404)
    return jsonify([serialize(p) for p in posts_repo.list_with_comment_counts(author_oid)])


@bp.post("/posts")
def create_post():
    data = request.get_json(silent=True) or {}
    author = members_repo.find_id(data.get("author_id"))
    if author is None:
        return error("누가 쓰는지 '나는 OO'에서 골라 주세요.")
    fields, message = validate_post(data)
    if message:
        return error(message)
    return jsonify(serialize(posts_service.create_post(author, fields))), 201


@bp.get("/posts/<post_id>")
def get_post(post_id):
    post = posts_repo.get(post_id)
    if post is None:
        return error("회고를 찾을 수 없어요.", 404)
    comments = posts_repo.list_comments(post["_id"])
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
    posts_service.update_post(post, fields)
    return get_post(post_id)


@bp.delete("/posts/<post_id>")
def delete_post(post_id):
    post, err = load_own_post(post_id, request.args.get("author_id"))
    if err:
        return err
    posts_service.delete_post(post)
    return "", 204


# ---------- 댓글 ----------

@bp.post("/posts/<post_id>/comments")
def create_comment(post_id):
    post_oid = to_object_id(post_id)
    if post_oid is None or not posts_repo.exists(post_oid):
        return error("회고를 찾을 수 없어요.", 404)
    data = request.get_json(silent=True) or {}
    author = members_repo.find_id(data.get("author_id"))
    if author is None:
        return error("누가 쓰는지 '나는 OO'에서 골라 주세요.")
    content = clean_text(data.get("content"))
    if not content:
        return error("댓글 내용을 입력해 주세요.")
    if len(content) > COMMENT_MAX:
        return error(f"댓글은 {COMMENT_MAX}자 이내로 써 주세요.")
    return jsonify(serialize(posts_service.add_comment(post_oid, author, content))), 201


@bp.delete("/comments/<comment_id>")
def delete_comment(comment_id):
    comment = posts_repo.get_comment(comment_id)
    if comment is None:
        return error("댓글을 찾을 수 없어요.", 404)
    if to_object_id(request.args.get("author_id")) != comment["author_id"]:
        return error("내가 쓴 댓글만 지울 수 있어요.", 403)
    posts_service.delete_comment(comment)
    return "", 204
