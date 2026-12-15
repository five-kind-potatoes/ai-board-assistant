"""게시글 작성·수정 업무 흐름: 입력 검증 → 저장 → RAG 색인 갱신.

HTTP를 모르므로 HTTP API와 향후 문서→게시글 MCP 도구가 같은 규칙으로 글을 남긴다.
원본 문서 파싱·중복·실패 정책은 아직 정하지 않았으므로 여기 두지 않는다.
잘못된 입력은 저장 전에 ValidationError로 알린다. rag는 꺼져 있으면 None이다.
"""
from .posts_validation import validate_post, validate_post_update


def create_post(store, rag, data):
    post = store.create(validate_post(data))
    if rag is not None:
        rag.post_changed(post["id"])
    return post


def update_post(store, rag, post_id, data):
    """없는 글이면 None을 돌려주고 색인을 건드리지 않는다."""
    post = store.update(post_id, validate_post_update(data))
    if post and rag is not None:
        rag.post_changed(post_id)
    return post
