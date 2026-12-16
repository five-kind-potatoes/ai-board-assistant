"""AI 질문 HTTP API: /api/rag/ask(RAG 답변 + 일반 설명, 호환 유지)와 /api/explain(일반 설명만, 검색 없음)."""
from flask import Blueprint, abort, current_app, jsonify, request

from .posts_validation import ValidationError, validate_explain, validate_question, validate_note_draft
from .rag_answer import RagUnavailable
from .rag_documents import fingerprint

bp = Blueprint("rag", __name__, url_prefix="/api/rag")
# 노트 상세 패널의 일반 설명은 RAG가 아니므로 /api/rag 밖에 둔다.
explain_bp = Blueprint("explain", __name__)

NOT_CONFIGURED = "AI 도우미가 꺼져 있습니다. 서버에 GEMINI_API_KEY를 설정한 뒤 다시 시작해 주세요."
UNAVAILABLE = "AI 답변을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요."
SEARCH_CHUNKS = 30  # shortcut: 조각 상위 30개만 Notebook으로 묶는다, Notebook이 수백 개를 넘어 결과가 모자라면 늘린다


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


@bp.post("/brief")
def brief():
    """Agent 근거 질문용 짧은 안내: /ask와 같은 검색·기준 점수·출처 정책으로 노트 조각만 근거 삼은 1~2문장.
    근거가 없거나 모델이 근거 부족이라 하면 200 grounded=false·출처 없음, 모델 실패·빈 답은 503."""
    try:
        question = validate_question(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))
    answerer = current_app.extensions.get("rag_answerer")
    if answerer is None:
        abort(503, description=NOT_CONFIGURED)
    try:
        return jsonify(answerer.brief(question))
    except RagUnavailable:
        current_app.logger.exception("짧은 근거 안내 실패")  # 질문·노트 내용은 남기지 않는다
        abort(503, description=UNAVAILABLE)


@bp.post("/search")
def search():
    """목록 화면 의미 검색: 기존 Chroma 조각 벡터로 질의와 가까운 Notebook을 점수 순으로(Notebook마다 최고 조각 점수).
    RAG 답변과 같은 기준(RAG_MIN_SCORE) 미만은 뺀다. LLM은 부르지 않고 질의 embedding 1회만 쓴다."""
    try:
        question = validate_question(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))
    rag = current_app.extensions.get("rag_sync")
    if rag is None:
        abort(503, description="의미 검색이 꺼져 있습니다. 서버에 GEMINI_API_KEY를 설정한 뒤 다시 시작해 주세요.")
    try:
        hits = rag.index.search(question, SEARCH_CHUNKS)
    except Exception:
        current_app.logger.exception("의미 검색 실패")
        abort(503, description="의미 검색을 지금 할 수 없습니다. 잠시 후 다시 시도해 주세요.")
    min_score = current_app.config["RAG_MIN_SCORE"]
    best = {}
    for hit in hits:
        if hit["score"] >= min_score and hit["score"] > best.get(hit["post_id"], -1):
            best[hit["post_id"]] = hit["score"]
    titles = {p["id"]: p["title"] for p in current_app.extensions["post_store"].list_summaries()}  # 색인에만 남은 글 제외
    results = [{"id": pid, "title": titles[pid], "score": score} for pid, score in best.items() if pid in titles]
    return jsonify(results=sorted(results, key=lambda r: -r["score"]), min_score=min_score)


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
            abort(404, description="Notebook을 찾을 수 없습니다.")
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
        abort(404, description="Notebook을 찾을 수 없습니다.")
    try:
        return jsonify(drafter.draft(question, answer, post["body"]))
    except RagUnavailable:
        current_app.logger.exception("note 초안 생성 실패")
        abort(503, description="Sticky Memo 초안을 만들 수 없습니다. 잠시 후 다시 시도해 주세요.")


@bp.get("/posts/<post_id>")
def post_index_status(post_id):
    """그 글의 현재 내용이 색인됐는지(읽기 전용, embedding 호출 없음). RagSync는 실패를 로그로만 남기므로
    MCP 등 저장 호출자가 이 경로로 결과를 확인한다. indexed: 조각이 있고 모두 현재 지문, stale: 옛 지문, not_indexed: 조각 없음."""
    rag = current_app.extensions.get("rag_sync")
    if rag is None:
        abort(503, description="RAG 색인이 꺼져 있습니다. 서버에 GEMINI_API_KEY를 설정한 뒤 다시 시작해 주세요.")
    post = current_app.extensions["post_store"].get(post_id)
    if post is None:
        abort(404, description="Notebook을 찾을 수 없습니다.")
    prints = rag.index.post_fingerprints(post["id"])
    status = "not_indexed" if not prints else "indexed" if set(prints) == {fingerprint(post)} else "stale"
    return jsonify(post_id=post["id"], status=status, chunks=len(prints))
