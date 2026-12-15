"""RAG 본문 조각 = 퀴즈 구간 안 하위 분할(RAG_TESTS.md T20~T25). 가짜 embedding·임시 Chroma만 쓴다."""
import hashlib
import json
import re

import pytest

from board import rag_documents, study
from board.rag_documents import fingerprint, post_to_chunks
from board.rag_index import open_index
from tests.test_rag import FakeEmbed, para, sample_post, shared_len


def norm(text):
    return " ".join(text.split())


def body_chunks(body):
    return [c for c in post_to_chunks(sample_post(body=body, comments=[])) if c["kind"] == "body"]


BODIES = {
    "h1~h6": "# A\n\n" + para("a") + "\n\n## B\n\n" + para("b") + "\n\n#### D\n\n" + para("d") + "\n\n###### F\n\n짧은 끝",
    "서론+빈 장": "서론 문장입니다.\n\n# 빈 장\n\n## 내용 장\n\n" + para("c"),
    "펜스 안 #": "# 코드\n\n```md\n# 코드 안 제목\n\n## 또 하나\n```\n\n" + para("x") + "\n\n# 다음\n\n" + para("y"),
    "긴 구간": "# 긴 구간\n\n" + "\n\n".join(para(i) for i in range(12)) + "\n\n# 뒤\n\n" + para("z"),
    "제목 없음": "\n\n".join(para(i) for i in range(3)),
}


@pytest.mark.parametrize("name", BODIES)
def test_t20_every_body_chunk_lies_inside_exactly_its_quiz_section_in_order_without_loss(name):
    body = BODIES[name]
    parts = study.quiz_sections(body)
    chunks = body_chunks(body)
    indexes = [c["section_index"] for c in chunks]
    assert indexes == sorted(indexes)  # 구간 순서
    assert set(indexes) == {i for i, p in enumerate(parts) if p.strip()}  # 빈 구간 말고 모두 덮는다
    for c in chunks:
        i = c["section_index"]
        assert norm(c["content"]) in norm(parts[i]), (name, i)  # 구간 경계를 넘지 않는다
        assert c["section_title"] == study.section_title(parts[i])
    for i, part in enumerate(parts):  # 내용 손실 없음: 구간의 모든 줄이 그 구간 조각 어딘가에 있다
        joined = norm(" ".join(c["content"] for c in chunks if c["section_index"] == i))
        for line in part.splitlines():
            assert norm(line) in joined, (name, i, line)


def test_t21_fenced_hash_is_not_a_section_and_short_sections_are_not_merged():
    chunks = body_chunks(BODIES["펜스 안 #"])
    assert [c["section_index"] for c in chunks] == [0, 1]
    assert "# 코드 안 제목" in chunks[0]["content"] and "## 또 하나" in chunks[0]["content"]
    short = body_chunks("# 짧은 구역\n\n짧다\n\n# 다음 구역\n\n둘째")
    assert [(c["section_index"], c["section"], c["content"]) for c in short] == [
        (0, "짧은 구역", "# 짧은 구역\n\n짧다"), (1, "다음 구역", "# 다음 구역\n\n둘째")]
    assert "구역: 짧은 구역\n" in short[0]["text"] and "태그: network, tcp" in short[0]["text"]  # 맥락은 앞머리로


def test_fenced_comment_at_start_of_split_quiz_section_keeps_real_heading():
    opening = "# 실제 구역\n\n```python\n"
    before_comment = opening + "x" * (2400 - len(opening) - 1) + "\n"
    body = before_comment + "# code comment not a heading\nprint('ok')\n```\n\n# 다음 구역\n\n끝"
    sections = study.quiz_sections(body)
    assert sections[1].startswith("# code comment not a heading\n")
    chunks = post_to_chunks({"id": "fence-test", "title": "테스트", "body": body, "tags": [], "comments": []})
    body_chunks = [chunk for chunk in chunks if chunk["kind"] == "body"]
    continued = [chunk for chunk in body_chunks if chunk["section_index"] == 1]
    assert continued
    assert all(chunk["section"] == "실제 구역" for chunk in continued)
    assert all("구역: 실제 구역\n" in chunk["text"] for chunk in continued)
    assert all("구역: code comment not a heading" not in chunk["text"] for chunk in continued)
    assert all(chunk["section"] == "다음 구역" for chunk in body_chunks if chunk["section_index"] == 2)


def test_t22_long_section_subsplits_with_overlap_only_inside_the_section():
    chunks = body_chunks(BODIES["긴 구간"])
    assert all(len(c["content"]) <= 1200 for c in chunks)
    for prev, nxt in zip(chunks, chunks[1:]):
        if prev["section_index"] == nxt["section_index"]:
            assert 150 <= shared_len(prev["content"], nxt["content"]) <= 200
        else:
            assert shared_len(prev["content"], nxt["content"]) == 0  # 구간 경계를 넘는 겹침 없음
    assert len({c["section_index"] for c in chunks}) >= 3  # 2400자 넘는 퀴즈 구간이 나뉜 뒤 각각 하위 분할
    # 나뉜 뒷조각도 부모 제목을 구역으로 단다
    assert all(c["section"] == "긴 구간" for c in chunks if "뒤" != c["section"])


def test_t23_body_chunks_store_section_index_and_title_comments_do_not(tmp_path):
    embed = FakeEmbed()
    index = open_index(str(tmp_path / "chroma"), embed)
    post = sample_post(body=BODIES["h1~h6"])
    index.replace_post(post)
    got = index.collection.get(include=["metadatas"])
    body = [m for m in got["metadatas"] if m["kind"] == "body"]
    comments = [m for m in got["metadatas"] if m["kind"] == "comment"]
    assert body and comments
    assert sorted({m["section_index"] for m in body}) == [0, 1, 2, 3]
    assert all(isinstance(m["section_index"], int) and m["section_title"] for m in body)
    assert all("section_index" not in m and "section_title" not in m for m in comments)
    # 검색 결과 형식(출처·점수)은 그대로다
    [hit] = index.search(next(c["text"] for c in post_to_chunks(post) if c["kind"] == "comment"), 1)
    assert set(hit) == {"post_id", "title", "section", "text", "score"} and hit["score"] == pytest.approx(1.0)


def test_t24_one_shared_split_function_for_quiz_and_rag():
    from board import sections
    assert study.quiz_sections is sections.quiz_sections is rag_documents.quiz_sections
    assert study.section_title is sections.section_title
    for module in ("study.py", "rag_documents.py"):
        source = open(f"board/{module}", encoding="utf-8").read()
        assert not re.search(r"^def (quiz_sections|section_title|_sections|_merge_short)\b", source, re.M), module
    assert "from .study" not in open("board/sections.py", encoding="utf-8").read()  # 순환 import 없음


def test_t25_fingerprint_includes_chunk_rule_version_so_reindex_updates(tmp_path, monkeypatch):
    post = sample_post(body=BODIES["h1~h6"])
    content_only = [post["title"], post["body"], list(post["tags"]),
                    [[c["author"], c["body"]] for c in post["comments"]]]
    old = hashlib.sha256(json.dumps(content_only, ensure_ascii=False).encode()).hexdigest()
    assert fingerprint(post) != old  # 이전(내용만) 지문으로 저장된 색인은 unchanged로 남지 않는다
    index = open_index(str(tmp_path / "chroma"), FakeEmbed())
    monkeypatch.setattr(rag_documents, "CHUNK_RULE_VERSION", "old-rule")
    index.replace_post(post)
    monkeypatch.undo()
    assert index.reindex([post]) == {"added": 0, "updated": 1, "deleted": 0, "unchanged": 0}
    assert index.reindex([post]) == {"added": 0, "updated": 0, "deleted": 0, "unchanged": 1}
