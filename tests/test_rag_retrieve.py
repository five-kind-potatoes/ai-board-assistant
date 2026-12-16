"""RAG 4단계: 검색. 임베딩 API 없이 확인합니다.

- 순위/필터 같은 "구조"는 FakeEmbedder(n-gram)와 임시 Chroma로,
- 임계값 경계처럼 "정확한 유사도"가 필요한 것은 손으로 벡터를 지정해서 확인합니다.
  (질문 벡터 [1,0,0,0], 글 벡터 [s, √(1-s²), 0, 0] → 코사인 유사도가 정확히 s)
실제 의미 검색 품질(ETH ↔ 이더리움)과 임계값 값은 진짜 Gemini로만 확인할 수 있습니다 (python -m rag.tune).
"""
import math

import chromadb
import pytest

from rag.chunking import chunk_documents
from rag.documents import load_documents_from_db, post_to_document
from rag.embedding import Embedder, EmbeddingError, FakeEmbedder
from rag.index import open_collection, sync_index
from rag.retrieve import Hit, IndexEmptyError, QuestionError, build_where, retrieve, select_hits


@pytest.fixture
def client(tmp_path):
    return chromadb.PersistentClient(path=str(tmp_path / "chroma"))


def make_post(pid, title="제목", body="본문 문장입니다.", coins=("ETH",), comments=()):
    return {
        "id": pid, "title": title, "summary": "", "body": body, "author": "student01",
        "tags": ["분석"], "coins": list(coins), "sentiment": "neutral", "source": None,
        "created_at": "2026-12-11T09:00:00",
        "comments": [{"author": "u", "body": b, "created_at": "2026-12-11T09:10:00"} for b in comments],
    }


def chunks_of(*posts, max_chars=500):
    return chunk_documents([post_to_document(p) for p in posts], max_chars=max_chars)


# ---------- 손으로 지정한 벡터 (유사도를 정확히 알 수 있음) ----------

class StubEmbedder(Embedder):
    model_id, dim = "stub-4d", 4

    def embed_query(self, text):
        return [1.0, 0.0, 0.0, 0.0]


def vec(similarity):
    return [similarity, math.sqrt(1 - similarity ** 2), 0.0, 0.0]


def put(col, chunk, similarity):
    """chunk를 질문 [1,0,0,0]과의 유사도가 정확히 similarity가 되는 벡터로 저장."""
    col.upsert(ids=[chunk.chunk_id], embeddings=[vec(similarity)], documents=[chunk.text],
               metadatas=[{**chunk.metadata, "content_hash": chunk.content_hash}])


@pytest.fixture
def stub_col(client):
    return open_collection(client, StubEmbedder())


def by_id(result):
    return [h.chunk_id for h in result.hits]


# ---------- 질문 검사 ----------

@pytest.mark.parametrize("bad", ["", "   ", "​\n\t"])
def test_empty_question_is_rejected_before_calling_api(stub_col, bad):
    emb = FakeEmbedder()
    put(stub_col, chunks_of(make_post(1))[0], 0.9)
    with pytest.raises(QuestionError, match="질문을 입력"):
        retrieve(bad, emb, stub_col)
    assert emb.calls == 0                                      # 임베딩 API를 부르지 않음 (한도 절약)


def test_too_long_question_is_rejected(stub_col):
    put(stub_col, chunks_of(make_post(1))[0], 0.9)
    with pytest.raises(QuestionError, match="500자"):
        retrieve("가" * 501, FakeEmbedder(), stub_col)


def test_empty_index_gives_clear_error(client):
    col = open_collection(client, FakeEmbedder())
    with pytest.raises(IndexEmptyError, match="rag.index"):
        retrieve("이더리움 소식", FakeEmbedder(), col)


def test_embedding_failure_propagates_for_the_caller_to_report(stub_col):
    class Down(StubEmbedder):
        def embed_query(self, text):
            raise EmbeddingError("한도 초과", retryable=True)

    put(stub_col, chunks_of(make_post(1))[0], 0.9)
    with pytest.raises(EmbeddingError):
        retrieve("질문", Down(), stub_col)


# ---------- 코인 필터 ----------

def test_build_where_none_one_and_many():
    assert build_where([]) is None
    assert build_where(["ETH"]) == {"coin_ETH": True}
    assert build_where(["ETH", "BTC"]) == {"$or": [{"coin_ETH": True}, {"coin_BTC": True}]}


def test_coin_in_question_filters_results_even_with_alias(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    # 두 글 모두 질문과 글자가 많이 겹치지만 코인이 다름
    sync_index(chunks_of(make_post(1, title="현물 ETF 유입", body="현물 ETF 자금 유입", coins=("BTC",)),
                         make_post(2, title="현물 ETF 유입", body="현물 ETF 자금 유입", coins=("ETH",))), emb, col)
    res = retrieve("이더리움 현물 ETF 자금 유입", emb, col, threshold=0.0)      # '이더리움' → ETH 필터
    assert res.coins == ["ETH"] and res.where == {"coin_ETH": True}
    assert {h.post_id for h in res.hits} == {2}                               # 임베딩만으로는 못 가를 것을 필터가 가름


def test_two_coins_use_or(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    sync_index(chunks_of(make_post(1, coins=("BTC",)), make_post(2, coins=("ETH",)),
                         make_post(3, coins=("DOGE",))), emb, col)
    res = retrieve("이더리움이랑 BTC 비교", emb, col, threshold=0.0)
    assert res.coins == ["ETH", "BTC"]
    assert {h.post_id for h in res.hits} == {1, 2}                            # DOGE 글은 제외


def test_no_coin_means_no_filter(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    sync_index(chunks_of(make_post(1, coins=("BTC",)), make_post(2, coins=("ETH",))), emb, col)
    res = retrieve("금리 인하 전망", emb, col, threshold=0.0)
    assert res.where is None and res.coins == [] and not res.relaxed
    assert {h.post_id for h in res.hits} == {1, 2}


def test_filter_with_no_evidence_is_relaxed_and_marked(stub_col):
    put(stub_col, chunks_of(make_post(1, coins=("BTC",)))[0], 0.40)           # BTC 글은 임계값 미달
    put(stub_col, chunks_of(make_post(2, coins=("ETH",)))[0], 0.90)           # ETH 글은 통과
    res = retrieve("비트코인 소식", StubEmbedder(), stub_col, threshold=0.68)
    assert res.relaxed is True and res.where is None
    assert [h.post_id for h in res.hits] == [2]                               # 필터 없이 다시 찾아서 발견


def test_relaxation_does_not_hide_true_insufficiency(stub_col):
    put(stub_col, chunks_of(make_post(1, coins=("BTC",)))[0], 0.40)
    res = retrieve("비트코인 소식", StubEmbedder(), stub_col, threshold=0.68)
    assert res.insufficient and res.relaxed and res.best_similarity == pytest.approx(0.40, abs=1e-4)


def test_unfiltered_question_is_not_marked_relaxed(stub_col):
    put(stub_col, chunks_of(make_post(1))[0], 0.40)
    res = retrieve("소식 알려줘", StubEmbedder(), stub_col, threshold=0.68)
    assert res.insufficient and res.relaxed is False


# ---------- 임계값 ----------

def test_threshold_boundary_is_inclusive_in_select_hits():
    def hit(s):
        return Hit("c", 1, "t", "body", s, "x", {})
    assert select_hits([hit(0.70)], 0.70, 5, False) != []                      # 같으면 통과 (>=)
    assert select_hits([hit(0.6999)], 0.70, 5, False) == []


def test_threshold_in_chroma_pipeline(stub_col):
    put(stub_col, chunks_of(make_post(1, coins=()))[0], 0.70)
    assert retrieve("질문", StubEmbedder(), stub_col, threshold=0.699).hits
    assert not retrieve("질문", StubEmbedder(), stub_col, threshold=0.701).hits


def test_similarity_is_one_minus_cosine_distance(stub_col):
    put(stub_col, chunks_of(make_post(1, coins=()))[0], 0.80)
    hit = retrieve("질문", StubEmbedder(), stub_col, threshold=0.0).hits[0]
    assert hit.similarity == pytest.approx(0.80, abs=1e-4)


def test_hits_are_sorted_by_similarity_and_limited_to_k(stub_col):
    for i, s in enumerate([0.70, 0.95, 0.80, 0.75, 0.90, 0.85, 0.72], start=1):
        put(stub_col, chunks_of(make_post(i, body=f"본문 {i}번", coins=()))[0], s)
    res = retrieve("질문", StubEmbedder(), stub_col, k=3, threshold=0.0)
    assert [h.post_id for h in res.hits] == [2, 5, 6]


def test_k_larger_than_collection_is_fine(stub_col):
    put(stub_col, chunks_of(make_post(1, coins=()))[0], 0.9)
    assert len(retrieve("질문", StubEmbedder(), stub_col, k=50, threshold=0.0).hits) == 1


# ---------- 같은 글의 chunk, 댓글 규칙, 중복 ----------

def test_at_most_two_chunks_per_post(stub_col):
    long_body = " ".join(f"{i:02d}번 문장은 " + "가" * 40 + "다." for i in range(12))
    chunks = chunks_of(make_post(1, body=long_body, coins=()), max_chars=150)
    assert len(chunks) >= 4
    for i, c in enumerate(chunks):
        put(stub_col, c, 0.95 - i * 0.01)
    res = retrieve("질문", StubEmbedder(), stub_col, k=5, threshold=0.0)
    assert len(res.hits) == 2 and {h.post_id for h in res.hits} == {1}
    assert res.posts == [(1, "제목")]                                          # 인용은 글 단위로 한 번


def test_comment_chunk_needs_its_body_chunk(stub_col):
    body, comments = chunks_of(make_post(1, coins=(), comments=("출처가 어디죠?",)))
    put(stub_col, body, 0.60)                                                  # 본문은 임계값 미달
    put(stub_col, comments, 0.90)                                              # 댓글만 높음
    res = retrieve("질문", StubEmbedder(), stub_col, threshold=0.68)
    assert res.insufficient                                                    # 댓글만으로는 근거가 아님
    put(stub_col, body, 0.80)                                                  # 본문도 통과하면
    assert by_id(retrieve("질문", StubEmbedder(), stub_col, threshold=0.68)) == ["post-1#comments-0", "post-1#body-0"]


def test_opinion_question_allows_comment_only(stub_col):
    body, comments = chunks_of(make_post(1, coins=(), comments=("저는 반대예요.",)))
    put(stub_col, body, 0.60)
    put(stub_col, comments, 0.90)
    res = retrieve("이 글 댓글 반응이 어때?", StubEmbedder(), stub_col, threshold=0.68)
    assert by_id(res) == ["post-1#comments-0"] and res.hits[0].kind == "comments"


def test_identical_content_is_returned_once():
    def hit(cid, pid):
        return Hit(cid, pid, "t", "body", 0.9, "x", {"content_hash": "same"})
    assert len(select_hits([hit("a", 1), hit("b", 2)], 0.5, 5, False)) == 1


# ---------- fixture 데이터 (Fake 임베딩) ----------

def test_fixture_search_structure_with_fake_embedder(client, app):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    sync_index(chunk_documents(load_documents_from_db()), emb, col)
    res = retrieve("이더리움 현물 ETF 이틀 연속 유입", emb, col, threshold=0.0)
    assert res.coins == ["ETH"] and 2 in {h.post_id for h in res.hits}
    assert all(h.metadata["coin_ETH"] for h in res.hits)
    assert len(res.posts) == len({p for p, _ in res.posts})
