"""회고 글과 댓글 규칙. 저장한 뒤 RAG 조각도 맞춰요."""
from repositories import posts as posts_repo
from repositories import sprints as sprints_repo
from services import rag

TITLE_MAX = 100
CONTENT_MAX = 5000
TAGS_MAX = 5
TAG_LENGTH_MAX = 20


def clean_tags(value):
    """태그 목록을 다듬어요: 앞의 #과 공백을 떼고, 빈 것과 겹치는 것은 빼요. 문자열이면 쉼표로 나눠요.
    (태그 목록, 오류 문장)을 돌려줘요. 웹 화면과 MCP tool이 같은 규칙을 써요."""
    if value is None:
        return [], None
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        return None, "태그는 글자 목록이어야 해요."
    tags = []
    for raw in value:
        tag = raw.strip().lstrip("#").strip()
        if tag and tag not in tags:
            tags.append(tag)
    if len(tags) > TAGS_MAX:
        return None, f"태그는 {TAGS_MAX}개까지 붙일 수 있어요."
    if any(len(t) > TAG_LENGTH_MAX for t in tags):
        return None, f"태그 하나는 {TAG_LENGTH_MAX}자 이내로 써 주세요."
    return tags, None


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
