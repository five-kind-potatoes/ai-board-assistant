"""에이전트 API: 요청을 보고 tool을 골라 쓰며 답해요."""
from flask import Blueprint, jsonify, request

from helpers import clean_text, error
from routes.manager import read_question
from services import agent
from services import posts as posts_service

bp = Blueprint("agent", __name__, url_prefix="/api/agent")


def read_context(data):
    """화면이 함께 보내는 맥락: 보고 있는 글 id(post_id), 글 초안(draft: {title, content}). (맥락, 오류 문장)"""
    context = {}
    post_id = clean_text(data.get("post_id"))
    if post_id:
        context["post_id"] = post_id[:24]
    draft = data.get("draft")
    if draft is not None:
        if not isinstance(draft, dict):
            return None, "초안 형식이 맞지 않아요."
        title, content = clean_text(draft.get("title")), clean_text(draft.get("content"))
        if not content:
            return None, "점검할 초안 내용을 먼저 써 주세요."
        if len(title) > posts_service.TITLE_MAX or len(content) > posts_service.CONTENT_MAX:
            return None, f"초안은 제목 {posts_service.TITLE_MAX}자, 내용 {posts_service.CONTENT_MAX}자 이내여야 해요."
        context["draft"] = {"title": title, "content": content}
    return context or None, None


@bp.post("/run")
def run():
    """{"message": 요청, "post_id"?: 보고 있는 글, "draft"?: {title, content}}
    → 유형, 답변, 사용한 도구, 실패, 근거, 단계 (초안 점검이면 draft_review도)."""
    data = request.get_json(silent=True) or {}
    message, problem = read_question(data.get("message"))
    if problem:
        return error(problem)
    context, problem = read_context(data)
    if problem:
        return error(problem)
    try:
        return jsonify(agent.run(message, context))
    except agent.AgentError as e:
        return error(str(e), 503)
