"""회고 글과 댓글 규칙. 저장한 뒤 RAG 조각도 맞춰요."""
from repositories import posts as posts_repo
from repositories import sprints as sprints_repo
from services import rag


def create_post(author_oid, fields):
    """글을 쓰는 날의 스프린트를 자동으로 붙여서 저장해요."""
    sprint = sprints_repo.current()
    post = posts_repo.create(author_oid, sprint["_id"] if sprint else None, fields)
    rag.sync_post(post["_id"])
    return post


def update_post(post, fields):
    posts_repo.update(post["_id"], fields)
    # 제목이 바뀌면 댓글 조각 앞머리('OO' 글에 단 댓글)도 바뀌어요
    rag.sync_post(post["_id"], with_comments=fields.get("title") != post.get("title"))


def delete_post(post):
    """글을 지우면 그 글의 댓글도 함께 지워요."""
    posts_repo.delete_comments_of(post["_id"])
    posts_repo.delete(post["_id"])
    rag.remove_post(post["_id"])


def add_comment(post_oid, author_oid, content):
    comment = posts_repo.create_comment(post_oid, author_oid, content)
    rag.sync_comment(comment["_id"])
    return comment


def delete_comment(comment):
    posts_repo.delete_comment(comment["_id"])
    rag.remove_comment(comment["_id"])
