"""홈 그래프 HTTP API: 현재 글 목록과 저장된 벡터로 AI 추천 연결(시험 적용)을 요청마다 계산해 돌려준다."""
from flask import Blueprint, abort, current_app, jsonify

from .graph_links import MIN_SCORE, post_links, post_vectors, recommend_links

bp = Blueprint("graph", __name__, url_prefix="/api/graph")

NOT_CONFIGURED = "AI 추천 연결이 꺼져 있습니다. 서버에 GEMINI_API_KEY를 설정한 뒤 다시 시작해 주세요."


@bp.get("/links")
def links():
    # Gemini를 부르지 않고 Chroma에 이미 저장된 벡터만 읽는다. 결과는 저장하지 않는다.
    rag = current_app.extensions.get("rag_sync")
    if rag is None:
        abort(503, description=NOT_CONFIGURED)
    post_ids = [p["id"] for p in current_app.extensions["post_store"].list_summaries()]
    vectors = post_vectors(rag.index.body_vectors())
    # vector_post_ids: 현재 글 중 본문 벡터가 있는 글. 연결 0개와 미색인(계산 대상 아님)을 구분하게 한다.
    return jsonify(links=recommend_links(post_ids, vectors), min_score=MIN_SCORE,
                   vector_post_ids=[pid for pid in post_ids if pid in vectors])


@bp.get("/posts/<post_id>/links")
def links_for_post(post_id):
    """/links 결과 중 이 글이 낀 간선만 [{post_id, score}]. 그 글과 나머지 글 쌍만 계산한다."""
    rag = current_app.extensions.get("rag_sync")
    if rag is None:
        abort(503, description=NOT_CONFIGURED)
    post_ids = [p["id"] for p in current_app.extensions["post_store"].list_summaries()]
    if post_id not in post_ids:
        abort(404, description="Notebook을 찾을 수 없습니다.")
    # shortcut: 저장된 본문 벡터 전체를 읽는다(쌍 계산만 줄임). 글이 많아져 읽기가 병목이면 필요한 글 벡터만 읽는다.
    vectors = post_vectors(rag.index.body_vectors())
    return jsonify(links=post_links(post_id, post_ids, vectors), min_score=MIN_SCORE)
