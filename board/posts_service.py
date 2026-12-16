"""게시글 작성·수정 업무 흐름: 입력 검증 → 저장 → RAG 색인 갱신.

HTTP를 모르므로 HTTP API와 향후 문서→게시글 MCP 도구가 같은 규칙으로 글을 남긴다.
원본 문서 파싱·중복·실패 정책은 아직 정하지 않았으므로 여기 두지 않는다.
잘못된 입력은 저장 전에 ValidationError로 알린다. rag는 꺼져 있으면 None이다.
"""
from .posts_validation import validate_post, validate_post_update
from .sections import build_section_meta


def _with_section_meta(fields, comments, existing=None):
    """AI 점검의 구간 제목·note 분류를 현재 본문·note로 걸러 section_meta로 바꾼다. 아무 구간 필드도 없으면 기존 메타를
    건드리지 않는다. note 분류는 이번 점검이 본 note(reviewed_comment_ids와 분류 키)만 새 결과로 바꾸고, 점검 범위 밖의
    기존 분류는 그대로 둔다(최근 10개만 다시 점검해도 앞선 note 분류가 지워지지 않는다). 모두 저장 직전 다시 검증한다."""
    keys = ("section_titles", "comment_sections", "reviewed_comment_ids")
    if not any(k in fields for k in keys):
        return fields
    existing = existing or {}
    titles = fields.pop("section_titles", existing.get("titles", {}))
    new = fields.pop("comment_sections", {})
    reviewed = set(fields.pop("reviewed_comment_ids", [])) | set(new)
    notes = {cid: t for cid, t in (existing.get("comments") or {}).items() if cid not in reviewed} | new
    return {**fields, "section_meta": build_section_meta(fields["body"], comments, titles, notes)}


def create_post(store, rag, data):
    post = store.create(_with_section_meta(validate_post(data), []))
    if rag is not None:
        rag.post_changed(post["id"])
    return post


def update_post(store, rag, post_id, data):
    """없는 글이면 None을 돌려주고 색인을 건드리지 않는다."""
    fields = validate_post_update(data)
    if any(k in fields for k in ("section_titles", "comment_sections", "reviewed_comment_ids")):
        current = store.get(post_id)
        if current is None:
            return None
        # shortcut: 읽은 뒤 저장 사이에 추가된 note는 분류 없이 남는다(다음 점검 때 분류), 동시 편집이 잦아지면 조건부 갱신으로.
        fields = _with_section_meta(fields, current["comments"], current.get("section_meta"))
    post = store.update(post_id, fields)
    if post and rag is not None:
        rag.post_changed(post_id)
    return post
