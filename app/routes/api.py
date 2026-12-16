"""JSON API 라우트 (과제 5. 필수 API).

- GET  /api/posts                    게시글 목록 (?tag=, ?coin=, ?limit=)
- GET  /api/posts/<id>               게시글 상세 + 댓글
- POST /api/posts                    게시글 작성
- POST /api/posts/<id>/comments      댓글 작성
- POST /api/posts/<id>/reactions     호재/악재 반응 (과제 외 추가)
- POST /api/rag/ask                  질문 → 근거 있는 답변 (RAG)
- GET  /api/market/tickers           마켓 탭 시세 (업비트 원화, 3초 캐시)
- POST /api/agent/run                자연어 요청 → Agent (챗봇 팝업, 작성 화면 "AI로 점검")

오류 응답 형식: {"error": "<code>", "message": "<한국어 설명>"}
"""
import logging
import threading

from flask import Blueprint, current_app, jsonify, request

from app.market import MarketUnavailable, TickerCache
from db import repository as repo
from rag.embedding import UpstreamError
from rag.index import IndexMismatchError
from rag.retrieve import IndexEmptyError, QuestionError
from rag.service import NotConfigured, RagService, RateLimited

logger = logging.getLogger(__name__)
_rag_build_lock = threading.Lock()

bp = Blueprint("api", __name__)


def error(code: str, message: str, status: int):
    return jsonify({"error": code, "message": message}), status


def not_found():
    return error("not_found", "게시글을 찾을 수 없습니다.", 404)


def _json_body():
    data = request.get_json(silent=True)
    if data is None:
        raise repo.ValidationError("요청 본문은 JSON이어야 합니다 (Content-Type: application/json).")
    return data


@bp.errorhandler(repo.ValidationError)
def handle_validation_error(e):
    return error("invalid_input", str(e), 400)


@bp.get("/posts")
def list_posts():
    limit = request.args.get("limit", type=int)
    if limit is not None and not 1 <= limit <= 100:
        raise repo.ValidationError("limit은 1에서 100 사이여야 합니다.")
    posts = repo.list_posts(tag=request.args.get("tag"), coin=request.args.get("coin"), limit=limit)
    return jsonify([repo.post_to_dict(p, with_comments=False) for p in posts])


@bp.get("/posts/<int:post_id>")
def get_post(post_id: int):
    post = repo.get_post(post_id)
    return jsonify(repo.post_to_dict(post)) if post else not_found()


@bp.post("/posts")
def create_post():
    post = repo.create_post(_json_body())
    return jsonify(repo.post_to_dict(post)), 201


@bp.post("/posts/<int:post_id>/comments")
def create_comment(post_id: int):
    comment = repo.add_comment(post_id, _json_body())
    return (jsonify(repo.comment_to_dict(comment)), 201) if comment else not_found()


@bp.post("/posts/<int:post_id>/reactions")
def create_reaction(post_id: int):
    reactions = repo.add_reaction(post_id, _json_body().get("type"))
    return jsonify(reactions) if reactions else not_found()




# ---------- 마켓 시세 ----------

def _ticker_cache() -> TickerCache:
    """앱마다 캐시 하나. 테스트는 app.extensions["ticker_cache"]에 가짜 fetch를 쓴 캐시를 넣습니다."""
    return current_app.extensions.setdefault("ticker_cache", TickerCache())


@bp.get("/market/tickers")
def market_tickers():
    """마켓 탭 시세표. 브라우저가 5초마다 부르지만 업비트 호출은 캐시 덕분에 최대 3초에 1번입니다."""
    try:
        return jsonify(_ticker_cache().get())
    except MarketUnavailable:
        return error("upstream_unavailable", "업비트 시세를 지금 불러올 수 없습니다. 잠시 후 다시 시도해 주세요.", 503)


# ---------- RAG ----------

def _rag_service() -> RagService:
    """RAG 서비스를 첫 질문 때 만듭니다. 키가 없어도 게시판 API는 정상이어야 하므로 서버 시작 때 만들지 않습니다.

    테스트는 app.extensions["rag_service"]에 가짜 서비스를 미리 넣어 둡니다.
    """
    svc = current_app.extensions.get("rag_service")
    if svc is not None:
        return svc
    with _rag_build_lock:
        svc = current_app.extensions.get("rag_service")
        if svc is None:
            import chromadb

            from rag.index import build_embedder, chroma_path, open_collection
            from rag.llm import GeminiLLM

            try:
                embedder, llm = build_embedder(fake=False), GeminiLLM()
            except UpstreamError as e:                      # 키 없음, 종료된 모델 설정
                raise NotConfigured(str(e)) from None
            client = chromadb.PersistentClient(path=chroma_path())
            svc = RagService(embedder, llm, lambda emb: open_collection(client, emb))
            current_app.extensions["rag_service"] = svc
        return svc


@bp.post("/rag/ask")
def rag_ask():
    """질문 하나에 대해 저장된 게시글을 근거로 답합니다. 본문: {"question": "..."}"""
    data = _json_body()
    question = data.get("question") if isinstance(data, dict) else None
    if not isinstance(question, str):
        raise repo.ValidationError('요청 본문에 문자열 "question"이 필요합니다.')
    try:
        return jsonify(_rag_service().ask(question))
    except QuestionError as e:
        return error("invalid_input", str(e), 400)
    except RateLimited as e:
        resp, status = error("rate_limited", str(e), 429)
        resp.headers["Retry-After"] = str(e.retry_after)
        return resp, status
    except IndexEmptyError as e:
        return error("index_empty", str(e), 503)
    except IndexMismatchError as e:
        return error("index_mismatch", str(e), 503)
    except NotConfigured as e:
        logger.error("RAG not configured: %s", e)
        return error("not_configured", f"AI 도우미 설정이 필요합니다: {e}", 503)
    except UpstreamError as e:
        logger.error("RAG upstream error (code=%s): %s", e.code, e)    # 자세한 내용은 로그에만 (키는 이미 가려져 있음)
        if e.code == 429:
            return error("rate_limited", "AI 서비스 이용 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.", 429)
        if e.code in (401, 403):
            return error("not_configured", "AI 서비스 인증에 실패했습니다. 서버의 API 키 설정을 확인해 주세요.", 503)
        return error("upstream_error", "AI 서비스 호출에 실패했습니다. 잠시 후 다시 시도해 주세요.", 502)


# ---------- Agent ----------

def _agent_service():
    """Agent 서비스도 첫 요청 때 만듭니다 (RAG와 같은 이유). 테스트는 app.extensions["agent_service"]에 미리 넣습니다."""
    svc = current_app.extensions.get("agent_service")
    if svc is not None:
        return svc
    with _rag_build_lock:
        svc = current_app.extensions.get("agent_service")
        if svc is None:
            from agent.llm import GeminiAgentLLM
            from agent.service import AgentService, AgentUnavailable

            try:
                llm = GeminiAgentLLM()
            except UpstreamError as e:                      # 키 없음
                raise AgentUnavailable(str(e)) from None
            app = current_app._get_current_object()

            def rag_ask(question: str) -> dict:             # 스레드에서 불리므로 앱 컨텍스트를 직접 엶
                with app.app_context():
                    return _rag_service().ask(question)

            svc = AgentService(llm, rag_ask)
            current_app.extensions["agent_service"] = svc
        return svc


@bp.post("/agent/run")
def agent_run():
    """본문 예:
    챗봇:      {"question": "BTC 지금 얼마야?", "session_id": "abc", "post_id": 12(선택)}
    AI로 점검: {"mode": "check_draft", "draft": {"title": "...", "body": "..."}}
    실행이 중간에 멈춰도(반복 한도, tool 실패) 200으로 status="stopped"와 reason을 돌려줍니다. 화면이 그대로 보여 주면 됨.
    """
    from agent.service import AgentInputError, AgentRateLimited, AgentService, AgentUnavailable

    data = _json_body()
    try:
        AgentService.parse(data)                    # 형식 오류는 키·MCP 서버가 없어도 먼저 400으로
        return jsonify(_agent_service().run(data))
    except AgentInputError as e:
        return error("invalid_input", str(e), 400)
    except AgentRateLimited as e:
        resp, status = error("rate_limited", str(e), 429)
        resp.headers["Retry-After"] = str(e.retry_after)
        return resp, status
    except AgentUnavailable as e:
        logger.error("Agent unavailable: %s", e)
        return error("not_configured", str(e), 503)
