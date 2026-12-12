"""AI 매니저 API: 감자밭 기록으로 질문에 답하기 (RAG)."""
from flask import Blueprint, jsonify, request

from helpers import clean_text, error
from services import rag

bp = Blueprint("manager", __name__, url_prefix="/api/manager")

QUESTION_MAX = 500


def read_question(value):
    question = clean_text(value)
    if not question:
        return None, "질문을 입력해 주세요."
    if len(question) > QUESTION_MAX:
        return None, f"질문은 {QUESTION_MAX}자 이내로 써 주세요."
    return question, None


@bp.post("/ask")
def ask():
    """질문 → 답변과 근거."""
    question, message = read_question((request.get_json(silent=True) or {}).get("question"))
    if message:
        return error(message)
    try:
        return jsonify(rag.answer(question))
    except rag.RagError as e:
        return error(str(e), 503)


@bp.get("/search")
def search():
    """검색 결과만 (디버깅용). ?q=질문&k=개수"""
    question, message = read_question(request.args.get("q"))
    if message:
        return error(message)
    try:
        k = min(max(int(request.args.get("k", rag.TOP_K)), 1), 20)
    except ValueError:
        return error("k는 숫자여야 해요.")
    try:
        return jsonify(rag.search(question, k))
    except rag.RagError as e:
        return error(str(e), 503)
