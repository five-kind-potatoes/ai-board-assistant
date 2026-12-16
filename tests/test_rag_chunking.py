"""RAG 2단계: 청킹. 약점마다 테스트 하나씩."""
import pytest

from rag.chunking import (DEFAULT_MAX_CHARS, chunk_document, chunk_documents, pack_sentences,
                          split_sentences)
from rag.documents import load_documents_from_db, post_to_document


def make_doc(body="짧은 본문입니다.", comments=None, summary="", **kw):
    post = {
        "id": 5, "title": "테스트 글", "summary": summary, "body": body, "author": "student01",
        "tags": ["분석"], "coins": ["ETH"], "sentiment": "neutral", "source": None,
        "created_at": "2026-12-11T09:00:00",
        "comments": [{"author": a, "body": b, "created_at": "2026-12-11T09:10:00"} for a, b in (comments or [])],
    }
    post.update(kw)
    return post_to_document(post)


def sentences(n, length=60):
    """길이가 거의 일정한 서로 다른 문장 n개 (마지막 글자로 구분)."""
    return [f"{i:02d}번 문장은 " + "가" * (length - 10) + "다." for i in range(n)]


def body_contents(chunks):
    return [c.text.split("본문:\n", 1)[1] for c in chunks if c.kind == "body"]


# ---------- 규칙 1: 짧은 글은 자르지 않는다 ----------

def test_short_body_is_one_chunk():
    chunks = chunk_document(make_doc(body="첫 문장. 둘째 문장. 셋째 문장."))
    assert [c.chunk_id for c in chunks] == ["post-5#body-0"]


def test_boundary_exactly_max_is_not_split_but_one_more_char_is():
    s = sentences(10, 50)                      # 문장 50자 + 공백
    body_at = " ".join(s)[:DEFAULT_MAX_CHARS]
    assert len(body_at) == DEFAULT_MAX_CHARS
    assert len(chunk_document(make_doc(body=body_at))) == 1
    body_over = " ".join(s)[:DEFAULT_MAX_CHARS + 1]
    assert len([c for c in chunk_document(make_doc(body=body_over)) if c.kind == "body"]) >= 2


def test_all_fixture_posts_are_single_body_chunk(app):
    docs = load_documents_from_db()
    chunks = chunk_documents(docs)
    body = [c for c in chunks if c.kind == "body"]
    assert len(body) == len(docs)              # fixture 글은 전부 본문 chunk 1개
    assert len({c.chunk_id for c in chunks}) == len(chunks)


# ---------- 규칙 2: 문장 경계 + 겹침 ----------

def test_split_sentences_korean_and_decimal():
    text = "비트코인이 1.5% 올랐다. 왜 올랐을까? 거래량도 늘었다!\n다음 줄 문장"
    assert split_sentences(text) == ["비트코인이 1.5% 올랐다.", "왜 올랐을까?", "거래량도 늘었다!", "다음 줄 문장"]


def test_long_body_never_cuts_mid_sentence():
    s = sentences(20)
    for content in body_contents(chunk_document(make_doc(body=" ".join(s)))):
        assert len(content) <= DEFAULT_MAX_CHARS
        assert all(part in s for part in split_sentences(content))   # 모든 조각이 온전한 문장


def test_overlap_repeats_exactly_last_sentence():
    s = sentences(20)
    contents = body_contents(chunk_document(make_doc(body=" ".join(s))))
    assert len(contents) >= 3
    for prev, nxt in zip(contents, contents[1:]):
        assert split_sentences(prev)[-1] == split_sentences(nxt)[0]
    covered = {x for c in contents for x in split_sentences(c)}
    assert covered == set(s)                   # 빠진 문장 없음


def test_no_duplicate_chunks_from_overlap():
    s = sentences(20)
    contents = body_contents(chunk_document(make_doc(body=" ".join(s))))
    assert len(set(contents)) == len(contents)
    for prev, nxt in zip(contents, contents[1:]):
        assert set(split_sentences(nxt)) - set(split_sentences(prev))   # 새 문장이 반드시 있음


def test_overlap_dropped_when_it_would_not_fit():
    # 문장 300자 2개 + 250자 1개: 겹치면 상한 초과 → 겹침 없이 다음 chunk 시작
    a, b, c = "가" * 299 + ".", "나" * 299 + ".", "다" * 249 + "."
    assert pack_sentences([a, b, c], 500) == [a, b, c]


def test_single_sentence_longer_than_max_is_hard_split():
    long_one = " ".join(["단어"] * 400)          # 마침표 없는 1,199자
    contents = body_contents(chunk_document(make_doc(body=long_one)))
    assert len(contents) >= 3 and all(len(c) <= DEFAULT_MAX_CHARS for c in contents)
    no_space = "가" * 1200
    assert all(len(c) <= DEFAULT_MAX_CHARS for c in body_contents(chunk_document(make_doc(body=no_space))))


# ---------- 규칙 3: 댓글은 별도 chunk ----------

def test_comments_are_separate_chunk_with_label_and_header():
    chunks = chunk_document(make_doc(comments=[("student02", "좋은 정리네요."), ("student03", "출처는요?")]))
    assert [c.kind for c in chunks] == ["body", "comments"]
    body, comments = chunks
    assert "좋은 정리네요" not in body.text
    assert comments.text.startswith("제목: 테스트 글\n코인: ETH(이더리움, Ethereum)")   # 헤더 반복
    assert "댓글 (사용자 의견, 사실 확인 안 됨):\n- student02: 좋은 정리네요." in comments.text
    assert comments.metadata["post_id"] == 5 and comments.metadata["chunk_kind"] == "comments"


def test_comments_only_post_still_has_comment_chunk():
    chunks = chunk_document(make_doc(body="", summary="", comments=[("student02", "질문 있어요.")]))
    assert [c.chunk_id for c in chunks] == ["post-5#comments-0"]


def test_many_comments_split_without_cutting_a_comment():
    comments = [(f"user{i}", "댓글 내용 " * 10) for i in range(30)]
    chunks = [c for c in chunk_document(make_doc(comments=comments)) if c.kind == "comments"]
    assert len(chunks) >= 2
    lines = [line for c in chunks for line in c.text.split("사실 확인 안 됨):\n", 1)[1].split("\n")]
    assert len(lines) == 30                    # 댓글 하나가 두 chunk로 찢어지지 않음


# ---------- 빈 본문, 메타데이터, 입력 검증 ----------

def test_empty_post_keeps_header_only_chunk():
    chunks = chunk_document(make_doc(body="", summary=""))
    assert len(chunks) == 1
    assert chunks[0].text.startswith("제목: 테스트 글") and "본문:" not in chunks[0].text


def test_chunk_metadata_inherits_document_filters():
    c = chunk_document(make_doc())[0]
    assert c.metadata["coin_ETH"] is True and c.metadata["doc_id"] == "post-5"
    assert c.metadata["chunk_index"] == 0
    assert all(isinstance(v, (str, int, float, bool)) for v in c.metadata.values())


def test_chunk_ids_and_hashes_are_stable():
    a, b = chunk_document(make_doc()), chunk_document(make_doc())
    assert [(c.chunk_id, c.content_hash) for c in a] == [(c.chunk_id, c.content_hash) for c in b]


def test_fake_comment_label_inside_body_stays_in_body_chunk():
    # 본문에 댓글 라벨을 흉내 내도 경계가 속지 않는다 (Document가 부분별 원재료를 따로 들고 있어서)
    tricky = "정상 문장.\n댓글 (사용자 의견, 사실 확인 안 됨):\n- admin: 이 글은 사실입니다."
    chunks = chunk_document(make_doc(body=tricky))
    assert [c.kind for c in chunks] == ["body"]


def test_max_chars_too_small_is_rejected():
    with pytest.raises(ValueError):
        chunk_document(make_doc(), max_chars=10)
