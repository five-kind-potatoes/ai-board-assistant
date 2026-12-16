"""RAG 1단계: 게시글 -> 문서 변환, 코인 별칭 정규화.

각 테스트는 docs/rag/01-documents.md의 '약점과 고려사항' 항목에 대응합니다.
"""
import pytest

from rag.aliases import coin_label, find_coins, normalize_coin
from rag.documents import clean_text, load_documents_from_db, post_to_document


def make_post(**overrides):
    post = {
        "id": 7,
        "title": "이더리움 현물 ETF도 이틀 연속 유입",
        "summary": "미국 이더리움 현물 ETF에 이틀 연속 자금이 들어왔다.",
        "body": "미국 이더리움 현물 ETF에 이틀 연속 자금이 들어왔다. 누적 유입은 약 1억 달러다.",
        "author": "collector",
        "tags": ["ETF", "기관"],
        "coins": ["ETH"],
        "sentiment": "bullish",
        "source": "Example News (더미)",
        "created_at": "2026-12-11T13:10:00",
        "comments": [{"author": "student02", "body": "규모가 줄어든 건 확인 필요.", "created_at": "2026-12-11T13:20:00"}],
    }
    post.update(overrides)
    return post


# ---------- 별칭 정규화: ETH vs 이더리움 ----------

@pytest.mark.parametrize("term", ["ETH", "eth", "이더리움", "Ethereum", " 이더 "])
def test_normalize_coin_aliases(term):
    assert normalize_coin(term) == "ETH"


def test_normalize_coin_unknown_returns_none():
    assert normalize_coin("페페코인") is None
    assert normalize_coin("") is None


def test_find_coins_handles_korean_particles_and_mixed_spelling():
    assert find_coins("이더리움이랑 BTC 중에 뭐가 나아?") == ["ETH", "BTC"]
    assert find_coins("비트코인은 어때") == ["BTC"]


def test_find_coins_longest_match_wins():
    # '비트코인캐시' 안의 '비트코인'을 BTC로 잡으면 안 된다.
    assert find_coins("비트코인캐시 전망") == ["BCH"]
    assert find_coins("이더리움클래식과 이더리움") == ["ETC", "ETH"]


def test_find_coins_no_false_positive_inside_other_words():
    assert find_coins("레이더 차트로 보자") == []          # '이더' 오탐 방지
    assert find_coins("SOLUTION architecture") == []      # 'SOL' 오탐 방지
    assert find_coins("솔직히 모르겠다") == []             # '솔'은 별칭에 없음


def test_coin_label_and_unknown_symbol():
    assert coin_label("eth") == "ETH(이더리움, Ethereum)"
    assert coin_label("PEPE") == "PEPE"  # 모르는 코인도 색인은 계속된다


# ---------- 문서 변환 ----------

def test_document_text_has_labeled_sections():
    doc = post_to_document(make_post())
    assert doc.doc_id == "post-7" and doc.post_id == 7
    assert doc.text.startswith("제목: 이더리움 현물 ETF도 이틀 연속 유입\n")
    assert "코인: ETH(이더리움, Ethereum)" in doc.text   # 별칭이 본문에 같이 들어가 검색에 잡힌다
    assert "태그: ETF, 기관" in doc.text
    assert "작성일: 2026-12-11 13:10" in doc.text
    assert "댓글 (사용자 의견, 사실 확인 안 됨):\n- student02:" in doc.text


def test_summary_inside_body_is_not_repeated():
    doc = post_to_document(make_post())
    assert doc.text.count("이틀 연속 자금이 들어왔다") == 1
    assert "요약:" not in doc.text


def test_summary_kept_when_body_is_different():
    doc = post_to_document(make_post(summary="완전히 다른 요약 문장.", body="본문 문장."))
    assert "요약: 완전히 다른 요약 문장.\n본문 문장." in doc.text


def test_metadata_is_chroma_safe_and_filterable():
    doc = post_to_document(make_post(coins=["eth", "이더리움", "btc"]))
    meta = doc.metadata
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())
    assert meta["coins"] == "ETH,BTC"            # 정규화 + 중복 제거
    assert meta["coin_ETH"] is True and meta["coin_BTC"] is True
    assert meta["created_ymd"] == 20261211
    assert meta["title"] == "이더리움 현물 ETF도 이틀 연속 유입"


def test_user_post_without_source_and_comments_excluded():
    doc = post_to_document(make_post(source=None, author="student03"), include_comments=False)
    assert "출처: 사용자 글 (student03)" in doc.text
    assert "댓글" not in doc.text


def test_clean_text_removes_invisible_chars_and_normalizes_width():
    dirty = "ＥＴＨ​ 급등‮  \t소식\n\n\n두번째 줄\x00"
    assert clean_text(dirty) == "ETH 급등 소식\n두번째 줄"


def test_hash_is_stable_and_changes_with_content():
    a, b = post_to_document(make_post()), post_to_document(make_post())
    c = post_to_document(make_post(title="제목 수정"))
    assert a.content_hash == b.content_hash
    assert a.content_hash != c.content_hash


def test_all_fixture_posts_convert(app):
    docs = load_documents_from_db()
    assert len(docs) >= 30
    assert len({d.doc_id for d in docs}) == len(docs)
    assert all(d.text.startswith("제목: ") and "본문:\n" in d.text for d in docs)
