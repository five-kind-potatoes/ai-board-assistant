"""RAG 3단계 (2/2): Chroma 색인. API 없이 FakeEmbedder와 임시 폴더의 Chroma로 확인합니다."""
import chromadb
import pytest

from rag.chunking import chunk_document, chunk_documents
from rag.documents import load_documents_from_db, post_to_document
from rag.embedding import EmbeddingError, FakeEmbedder
from rag.index import IndexMismatchError, collection_name, main, open_collection, sync_index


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


class FlakyEmbedder(FakeEmbedder):
    """지정한 호출 번호(1부터)에서 실패하는 임베딩. retryable로 한도 초과/키 오류를 흉내 냅니다."""

    def __init__(self, fail_on=(), retryable=True, **kw):
        super().__init__(**kw)
        self.fail_on, self.retryable, self.attempts = set(fail_on), retryable, 0

    def embed_documents(self, items):
        self.attempts += 1
        if self.attempts in self.fail_on:
            raise EmbeddingError("fake failure", retryable=self.retryable)
        return super().embed_documents(items)


# ---------- 컬렉션 ----------

def test_collection_name_contains_model_and_dim():
    assert collection_name("gemini-embedding-2", 768) == "posts__gemini-embedding-2__768"
    assert collection_name("models/x y", 3) == "posts__models-x-y__3"
    assert collection_name("gemini-embedding-2", 768) != collection_name("gemini-embedding-2", 3072)


def test_collection_is_cosine_and_records_model(client):
    col = open_collection(client, FakeEmbedder())
    assert col.configuration["hnsw"]["space"] == "cosine"
    assert col.metadata == {"embedding_model": "fake-ngram-hash", "dim": 768, "doc_format": 1}


def test_reopen_same_settings_is_fine_and_different_dims_are_separate(client):
    a = open_collection(client, FakeEmbedder(dim=768))
    open_collection(client, FakeEmbedder(dim=768))
    b = open_collection(client, FakeEmbedder(dim=64))
    assert a.name != b.name and len(client.list_collections()) == 2


def test_model_mismatch_is_detected(client):
    emb = FakeEmbedder()
    # 같은 이름의 컬렉션이 다른 모델로 만들어져 있는 상황 (예: 설정 파일을 손으로 고침)
    client.create_collection(collection_name(emb.model_id, emb.dim),
                             metadata={"embedding_model": "other-model", "dim": 768, "doc_format": 1},
                             embedding_function=None)
    with pytest.raises(IndexMismatchError, match="--full"):
        open_collection(client, emb)


def test_doc_format_mismatch_is_detected(client):
    emb = FakeEmbedder()
    client.create_collection(collection_name(emb.model_id, emb.dim),
                             metadata={"embedding_model": emb.model_id, "dim": 768, "doc_format": 0},
                             embedding_function=None)
    with pytest.raises(IndexMismatchError):
        open_collection(client, emb)


def test_full_rebuild_empties_collection(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    sync_index(chunks_of(make_post(1)), emb, col)
    assert col.count() == 1
    assert open_collection(client, emb, full=True).count() == 0


# ---------- 저장되는 내용 ----------

def test_stored_row_has_vector_text_and_metadata_but_no_score(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    chunk = chunks_of(make_post(7, title="이더리움 ETF"))[0]
    sync_index([chunk], emb, col)
    row = col.get(ids=[chunk.chunk_id], include=["embeddings", "documents", "metadatas"])
    assert len(row["embeddings"][0]) == 768
    assert row["documents"][0] == chunk.text
    meta = row["metadatas"][0]
    assert meta["post_id"] == 7 and meta["title"] == "이더리움 ETF" and meta["coin_ETH"] is True
    assert meta["content_hash"] == chunk.content_hash and meta["embedding_model"] == "fake-ngram-hash"
    assert not any("score" in k or "similar" in k for k in meta)      # 유사도는 질문 때 계산됨


def test_cosine_distance_and_metadata_filter_work(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    sync_index(chunks_of(make_post(1, title="이더리움 ETF 유입", coins=("ETH",)),
                         make_post(2, title="이더리움 ETF 유입 분석", coins=("BTC",)),
                         make_post(3, title="도지코인 결제", body="전혀 다른 내용", coins=("DOGE",))), emb, col)
    q = emb.embed_query("제목: 이더리움 ETF 유입")
    res = col.query(query_embeddings=[q], n_results=3, include=["metadatas", "distances"])
    assert [m["post_id"] for m in res["metadatas"][0]][:2] in ([1, 2], [2, 1])
    assert res["distances"][0] == sorted(res["distances"][0])            # 가까운 순
    assert res["distances"][0][0] < 0.5 < res["distances"][0][-1]        # cosine 거리 = 1 - 유사도
    only_btc = col.query(query_embeddings=[q], n_results=3, where={"coin_BTC": True}, include=["metadatas"])
    assert [m["post_id"] for m in only_btc["metadatas"][0]] == [2]      # 정확한 필터


# ---------- 증분 색인 ----------

def test_first_run_adds_all_second_run_skips_all_without_api_calls(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    chunks = chunks_of(make_post(1), make_post(2, comments=("댓글",)))
    r1 = sync_index(chunks, emb, col)
    assert (r1.added, r1.skipped) == (3, 0) and col.count() == 3
    calls = emb.calls
    r2 = sync_index(chunks, emb, col)
    assert (r2.added, r2.updated, r2.skipped, r2.deleted) == (0, 0, 3, 0)
    assert emb.calls == calls                                            # API 호출 0


def test_editing_one_post_re_embeds_only_its_chunks(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    sync_index(chunks_of(make_post(1), make_post(2)), emb, col)
    before = emb.texts_embedded
    r = sync_index(chunks_of(make_post(1), make_post(2, body="수정된 본문입니다.")), emb, col)
    assert (r.updated, r.skipped) == (1, 1) and emb.texts_embedded == before + 1
    assert "수정된 본문" in col.get(ids=["post-2#body-0"])["documents"][0]


def test_new_comment_adds_chunk_and_leaves_body_chunk_alone(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    sync_index(chunks_of(make_post(1)), emb, col)
    r = sync_index(chunks_of(make_post(1, comments=("새 댓글",))), emb, col)
    assert (r.added, r.skipped) == (1, 1)


def test_deleted_post_and_shrunk_chunks_are_removed(client):
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    long_body = " ".join(f"{i:02d}번 문장은 " + "가" * 50 + "다." for i in range(12))
    sync_index(chunks_of(make_post(1, body=long_body), make_post(2), max_chars=200), emb, col)
    many = col.count()
    assert many > 3
    r = sync_index(chunks_of(make_post(1, body="짧아졌다."), max_chars=200), emb, col)   # 글 2 삭제 + 글 1 축소
    assert r.deleted == many - 1 and col.count() == 1
    assert col.get()["ids"] == ["post-1#body-0"]


def test_duplicate_chunk_ids_are_rejected(client):
    emb = FakeEmbedder()
    c = chunks_of(make_post(1))
    with pytest.raises(ValueError, match="중복"):
        sync_index(c + c, emb, open_collection(client, emb))


def test_fixture_posts_index_and_reindex_is_free(client, app):
    chunks = chunk_documents(load_documents_from_db())
    emb = FakeEmbedder()
    col = open_collection(client, emb)
    assert sync_index(chunks, emb, col).added == len(chunks) == col.count()
    again = sync_index(chunks, emb, col)
    assert again.skipped == len(chunks) and again.added == 0


# ---------- 실패 처리 ----------

def test_batches_and_interval(client):
    emb, sleeps = FakeEmbedder(), []
    col = open_collection(client, emb)
    sync_index(chunks_of(*[make_post(i) for i in range(1, 8)]), emb, col, batch_size=3,
               min_interval=0.5, sleep=sleeps.append)
    assert emb.calls == 3 and sleeps == [0.5, 0.5]                        # 7개 → 3+3+1, 사이에서만 쉼


def test_middle_batch_failure_keeps_others_and_rerun_fixes_only_missing(client):
    emb = FlakyEmbedder(fail_on={2}, retryable=True)
    col = open_collection(client, emb)
    chunks = chunks_of(*[make_post(i) for i in range(1, 8)])
    r = sync_index(chunks, emb, col, batch_size=3)
    assert len(r.failed) == 3 and r.added == 4 and col.count() == 4       # 1번, 3번 배치는 저장됨
    assert r.errors and "fake failure" in r.errors[0]
    before = emb.texts_embedded
    r2 = sync_index(chunks, emb, col, batch_size=3)                        # 다시 실행
    assert (r2.added, r2.skipped, r2.failed) == (3, 4, []) and emb.texts_embedded == before + 3


def test_non_retryable_error_stops_remaining_batches(client):
    emb = FlakyEmbedder(fail_on={1}, retryable=False)
    col = open_collection(client, emb)
    r = sync_index(chunks_of(*[make_post(i) for i in range(1, 8)]), emb, col, batch_size=3)
    assert emb.attempts == 1 and len(r.failed) == 7 and col.count() == 0


def test_wrong_vector_size_is_never_stored(client):
    class Bad(FakeEmbedder):
        def embed_documents(self, items):
            return [[0.1, 0.2, 0.3] for _ in items]                        # dim=768이라고 해놓고 3개짜리

    emb = Bad()
    col = open_collection(client, emb)
    r = sync_index(chunks_of(make_post(1)), emb, col)
    assert len(r.failed) == 1 and col.count() == 0 and "길이" in r.errors[0]


def test_chroma_itself_rejects_wrong_dimension(client):
    # 마지막 방어선: 우리 검사를 우회해도 Chroma가 컬렉션 차원과 다른 벡터를 거부한다.
    col = open_collection(client, FakeEmbedder(dim=8))
    col.upsert(ids=["a"], embeddings=[[0.1] * 8])
    with pytest.raises(Exception, match="dimension"):
        col.upsert(ids=["b"], embeddings=[[0.1] * 4])


# ---------- 명령줄 ----------

def test_cli_fake_run_then_rerun(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setenv("EMBED_MIN_INTERVAL_SEC", "0")
    from app import create_app
    from tests.fixtures.load import insert_fixture_posts
    create_app()                 # 위 DATABASE_PATH에 빈 DB 생성 (앱은 이제 자동 시드하지 않음)
    insert_fixture_posts()
    assert main(["--fake"]) == 0
    first = capsys.readouterr().out
    assert "추가 43" in first and "건너뜀 0" in first   # fixture 33개 = 본문 chunk 33 + 댓글 chunk 10
    assert main(["--fake"]) == 0
    assert "건너뜀 43" in capsys.readouterr().out
    assert main(["--fake", "--full"]) == 0
    assert "추가 43" in capsys.readouterr().out


def test_cli_without_key_prints_clear_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)     # 개발자 PC의 .env를 읽지 않게
    assert main([]) == 2
    assert "GOOGLE_API_KEY" in capsys.readouterr().err


# ---------- 설정 ----------

def test_shutdown_model_in_env_gives_clear_message(monkeypatch):
    from rag.index import build_embedder
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy")
    monkeypatch.setenv("EMBEDDING_MODEL", "models/text-embedding-004")
    with pytest.raises(EmbeddingError, match="gemini-embedding-2"):
        build_embedder(False)


def test_models_prefix_is_normalized(monkeypatch):
    from rag.index import build_embedder
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy")
    monkeypatch.setenv("EMBEDDING_MODEL", "models/gemini-embedding-2")
    assert build_embedder(False).model_id == "gemini-embedding-2"
