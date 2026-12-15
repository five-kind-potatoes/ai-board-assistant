"""에이전트 API: 요청을 보고 tool을 골라 쓰며 답해요."""
from flask import Blueprint, jsonify, request

from helpers import error
from routes.manager import read_question
from services import agent

bp = Blueprint("agent", __name__, url_prefix="/api/agent")


@bp.post("/run")
def run():
    """{"message": 요청} → 유형, 답변, 사용한 도구, 실패, 근거, 단계."""
    message, problem = read_question((request.get_json(silent=True) or {}).get("message"))
    if problem:
        return error(problem)
    try:
        return jsonify(agent.run(message))
    except agent.AgentError as e:
        return error(str(e), 503)
