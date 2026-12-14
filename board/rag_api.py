"""AI 질문 HTTP API: /api/rag/ask(RAG 답변 + 일반 설명, 호환 유지)와 /api/explain(일반 설명만, 검색 없음)."""
from flask import Blueprint, abort, current_app, jsonify, request

from .posts_validation import ValidationError, validate_explain, validate_question, validate_note_draft
from .rag_answer import RagUnavailable

bp = Blueprint("rag", __name__, url_prefix="/api/rag")
# 노트 상세 패널의 일반 설명은 RAG가 아니므로 /api/rag 밖에 둔다.
explain_bp = Blueprint("explain", __name__)

NOT_CONFIGURED = "AI 도우미가 꺼져 있습니다. 서버에 GEMINI_API_KEY를 설정한 뒤 다시 시작해 주세요."
UNAVAILABLE = "AI 답변을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요."


@bp.post("/ask")
def ask():
    try:
        question = validate_question(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))
    answerer = current_app.extensions.get("rag_answerer")
    if answerer is None:
        abort(503, description=NOT_CONFIGURED)
    try:
        return jsonify(answerer.ask_with_general(question))
    except RagUnavailable:
        current_app.logger.exception("RAG 답변 실패")
        abort(503, description=UNAVAILABLE)


@explain_bp.post("/api/explain")
def explain():
    """검색·embedding 없이 AI 일반 설명만 만든다(노트 상세 패널). post_id가 있으면 그 글의 제목·태그를 힌트로 넣는다."""
    try:
        question, post_id = validate_explain(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))
    explainer = current_app.extensions.get("general_explainer")
    if explainer is None:
        abort(503, description=NOT_CONFIGURED)
    topic = None
    if post_id is not None:
        topic = current_app.extensions["post_store"].get_topic(post_id)  # DB 장애는 앱 공통 503
        if topic is None:
            abort(404, description="게시글을 찾을 수 없습니다.")
    try:
        return jsonify(explainer.explain(question, topic))
    except RagUnavailable:
        current_app.logger.exception("일반 설명 실패")
        abort(503, description=UNAVAILABLE)


@explain_bp.post("/api/explain/note-draft")
def note_draft():
    """원문 본문을 서버에서 읽고, 설명과 비교한 Markdown note 초안만 돌려준다. 저장은 별도 확인 후 수행한다."""
    try:
        question, answer, post_id = validate_note_draft(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))
    drafter = current_app.extensions.get("note_drafter")
    if drafter is None:
        abort(503, description=NOT_CONFIGURED)
    post = current_app.extensions["post_store"].get(post_id)
    if post is None:
        abort(404, description="게시글을 찾을 수 없습니다.")
    try:
        return jsonify(drafter.draft(question, answer, post["body"]))
    except RagUnavailable:
        current_app.logger.exception("note 초안 생성 실패")
        abort(503, description="note 초안을 만들 수 없습니다. 잠시 후 다시 시도해 주세요.")
