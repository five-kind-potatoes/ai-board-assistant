"""회고 글과 댓글 규칙."""
from repositories import posts as posts_repo
from repositories import sprints as sprints_repo


def create_post(author_oid, fields):
    """글을 쓰는 날의 스프린트를 자동으로 붙여서 저장해요."""
    sprint = sprints_repo.current()
    return posts_repo.create(author_oid, sprint["_id"] if sprint else None, fields)


def update_post(post, fields):
    posts_repo.update(post["_id"], fields)


def delete_post(post):
    """글을 지우면 그 글의 댓글도 함께 지워요."""
    posts_repo.delete_comments_of(post["_id"])
    posts_repo.delete(post["_id"])


def add_comment(post_oid, author_oid, content):
    return posts_repo.create_comment(post_oid, author_oid, content)


def delete_comment(comment):
    posts_repo.delete_comment(comment["_id"])
