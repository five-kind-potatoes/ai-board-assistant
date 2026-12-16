"""홈 그래프 AI 추천 연결(시험 적용): 저장된 본문 조각 벡터만으로 계산하고 Gemini·DB 쓰기는 하지 않는다."""
import math

import pytest

from board import create_app
from board.graph_links import MIN_SCORE, post_links, post_vectors, recommend_links
from board.rag_index import open_index


def unit(deg):
    """각도(도)로 만든 2차원 단위 벡터: 두 벡터의 cosine = cos(각도 차)."""
    return [math.cos(math.radians(deg)), math.sin(math.radians(deg))]


def deg_for(score):
    return math.degrees(math.acos(score))


def pairs(links):
    return {frozenset((link["source"], link["target"])) for link in links}


# --- 연결 규칙 ---

def test_every_pair_above_threshold_links_once_even_if_not_the_closest():
    vectors = {"a": unit(0), "b": unit(10), "c": unit(30), "d": unit(80), "e": unit(85)}
    links = recommend_links(["a", "b", "c", "d", "e"], vectors, min_score=0.85)
    assert pairs(links) == {frozenset("ab"), frozenset("bc"), frozenset("ac"), frozenset("de")}
    assert len(links) == 4
    ab = next(link for link in links if pairs([link]) == {frozenset("ab")})
    assert ab["score"] == pytest.approx(math.cos(math.radians(10)), abs=1e-4)
    assert [link["score"] for link in links] == sorted((link["score"] for link in links), reverse=True)


def test_pair_below_threshold_is_not_linked_and_threshold_itself_is_included():
    vectors = {"a": unit(0), "b": unit(deg_for(0.70) - 0.01), "c": unit(180)}
    links = recommend_links(["a", "b", "c"], vectors, min_score=0.70)
    assert pairs(links) == {frozenset("ab")}  # c는 어느 글과도 기준 이상 연결이 없음
    assert recommend_links(["a", "b"], {"a": unit(0), "b": unit(deg_for(0.69))}, min_score=0.70) == []


def test_default_threshold_includes_rag_mcp_but_excludes_mcp_tcp():
    assert MIN_SCORE == 0.77  # 실제 저장 벡터 복사본의 0.7752와 0.7698 사이 임시 경계
    for score, included in [(0.7752, True), (0.7698, False)]:
        vectors = {"a": unit(0), "b": unit(deg_for(score))}
        assert bool(recommend_links(["a", "b"], vectors)) is included
    assert pairs(recommend_links(["a", "b"], {"a": unit(0), "b": unit(deg_for(0.77) - 0.01)})) == {frozenset("ab")}


def test_posts_without_vectors_or_missing_from_post_list_are_excluded():
    vectors = {"a": unit(0), "gone": unit(1), "b": unit(30), "zero": [0.0, 0.0]}
    links = recommend_links(["a", "b", "novec", "zero"], vectors, min_score=0)
    assert pairs(links) == {frozenset("ab")}  # 목록에 없는 gone이 더 가까워도 쓰지 않는다
    assert recommend_links(["a"], vectors, min_score=0) == []


def test_post_links_returns_only_that_posts_pairs_same_as_full_graph():
    vectors = {"a": unit(0), "b": unit(10), "c": unit(30), "d": unit(80), "e": unit(85), "gone": unit(1)}
    ids = ["a", "b", "c", "d", "e", "novec"]
    links = post_links("b", ids, vectors, min_score=0.85)
    assert links == [{"post_id": "a", "score": pytest.approx(math.cos(math.radians(10)), abs=1e-4)},
                     {"post_id": "c", "score": pytest.approx(math.cos(math.radians(20)), abs=1e-4)}]
    for pid in ids:  # 전체 그래프에서 그 글이 낀 간선만 고른 결과와 같다(점수·순서 포함)
        full = [{"post_id": l["target"] if l["source"] == pid else l["source"], "score": l["score"]}
                for l in recommend_links(ids, vectors, min_score=0.85) if pid in (l["source"], l["target"])]
        assert post_links(pid, ids, vectors, min_score=0.85) == full
    assert post_links("gone", ids, vectors, min_score=0) == []  # 목록에 없는 글
    assert post_links("novec", ids, vectors, min_score=0) == []  # 벡터 없는 글


def test_post_vector_is_mean_of_body_chunks_only():
    rows = [("a", "body", [1.0, 0.0]), ("a", "body", [0.0, 1.0]), ("a", "comment", [-5.0, -5.0]), ("b", "comment", [1.0, 0.0])]
    assert post_vectors(rows) == {"a": [0.5, 0.5]}


# --- 저장된 Chroma 벡터 읽기 ---

class NoCallEmbed:
    """Gemini 대신: 호출되면 실패한다(연결 계산은 embedding을 새로 만들지 않는다)."""

    def documents(self, items):
        raise AssertionError("embedding 호출 금지")

    def query(self, text):
        raise AssertionError("embedding 호출 금지")


def add_chunks(index, rows):
    index.collection.add(ids=[f"{pid}-{i}" for i, (pid, _, _) in enumerate(rows)], embeddings=[v for _, _, v in rows],
                         documents=["x"] * len(rows),
                         metadatas=[{"post_id": pid, "kind": kind, "title": pid, "fingerprint": "f", "section": ""}
                                    for pid, kind, _ in rows])


def test_body_vectors_reads_stored_body_chunks_without_embedding(tmp_path):
    index = open_index(str(tmp_path / "chroma"), NoCallEmbed())
    add_chunks(index, [("a", "body", [1.0, 0.0]), ("a", "comment", [0.0, 1.0]), ("b", "body", [0.0, 1.0])])
    rows = sorted((pid, kind, [float(x) for x in v]) for pid, kind, v in index.body_vectors())
    assert rows == [("a", "body", [1.0, 0.0]), ("b", "body", [0.0, 1.0])]


# --- API ---

class FakeStore:
    def __init__(self, ids):
        self.ids = ids

    def list_summaries(self):
        return [{"id": i} for i in self.ids]


def graph_app(tmp_path, ids, rows):
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True, "RAG_EMBED": NoCallEmbed(),
                      "RAG_CHROMA_DIR": str(tmp_path / "chroma")})
    app.extensions["post_store"] = FakeStore(ids)
    add_chunks(app.extensions["rag_sync"].index, rows)
    return app


def test_links_api_returns_links_for_current_posts_from_stored_vectors(tmp_path):
    rows = [("a", "body", unit(0)), ("b", "body", unit(20)), ("b", "comment", unit(90)),
            ("c", "body", unit(120)), ("deleted", "body", unit(1))]
    app = graph_app(tmp_path, ["a", "b", "c", "novec"], rows)
    before = app.extensions["rag_sync"].index.collection.count()
    res = app.test_client().get("/api/graph/links")
    assert res.status_code == 200
    data = res.get_json()
    assert set(data) == {"links", "min_score", "vector_post_ids"} and data["min_score"] == MIN_SCORE
    assert data["vector_post_ids"] == ["a", "b", "c"]  # 현재 글 중 본문 벡터가 있는 글: 연결 0개와 미색인을 구분하는 데 쓴다
    assert len(data["links"]) == 1  # a–b 0.94, c는 가장 비슷한 b와도 0.80 미만
    link = data["links"][0]
    assert set(link) == {"source", "target", "score"}
    assert {link["source"], link["target"]} == {"a", "b"}
    assert link["score"] == pytest.approx(math.cos(math.radians(20)), abs=1e-4)
    assert app.extensions["rag_sync"].index.collection.count() == before  # 계산 결과를 저장하지 않는다


def test_links_api_without_rag_is_503_json():
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    for url in ("/api/graph/links", "/api/graph/posts/a/links"):
        res = app.test_client().get(url)
        assert res.status_code == 503 and res.get_json()["error"]["message"]


def test_post_links_api_returns_only_that_posts_links_from_stored_vectors(tmp_path):
    rows = [("a", "body", unit(0)), ("b", "body", unit(20)), ("c", "body", unit(25)), ("c", "comment", unit(0)),
            ("deleted", "body", unit(1))]
    app = graph_app(tmp_path, ["a", "b", "c", "novec"], rows)
    web = app.test_client()
    data = web.get("/api/graph/posts/a/links").get_json()
    assert set(data) == {"links", "min_score"} and data["min_score"] == MIN_SCORE
    assert [l["post_id"] for l in data["links"]] == ["b", "c"]  # b–c 간선은 a와 무관해 빠진다
    assert data["links"][0]["score"] == pytest.approx(math.cos(math.radians(20)), abs=1e-4)
    assert len(web.get("/api/graph/links").get_json()["links"]) == 3  # 전체 그래프 API는 그대로
    assert web.get("/api/graph/posts/novec/links").get_json()["links"] == []
    res = web.get("/api/graph/posts/deleted/links")  # 목록에 없는 글(벡터만 남음)
    assert res.status_code == 404 and res.get_json()["error"]["message"]
