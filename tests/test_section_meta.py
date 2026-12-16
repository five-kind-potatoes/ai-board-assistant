"""AI 점검의 구간 제목·note 구간 분류(section_meta): 구간 경계(section_index)는 바꾸지 않고 표시 제목·분류만 더한다."""
import json
import os
import uuid
from unittest.mock import Mock

import pytest

from board import create_app
from board.editor_ai import EditorSuggester
from board.posts_service import create_post, update_post
from board.posts_validation import ValidationError, validate_post
from board.rag_documents import fingerprint, post_to_chunks
from board.sections import (build_section_meta, comment_sections, quiz_sections, section_hash, section_titles)
from board.study import concept_board

BODY = "도입 문단은 제목이 없다.\n\n# TCP\n연결을 맺는다.\n"
INTRO, TCP = quiz_sections(BODY)


class FakeChat:
    def __init__(self, response):
        self.response, self.calls = response, []

    def generate(self, instruction, prompt):
        self.calls.append((instruction, prompt))
        return self.response


def ai(**extra):
    return json.dumps({"title": "TCP", "tags": [], "issues": [], **extra}, ensure_ascii=False)


# --- 표시 제목 해석 ------------------------------------------------------------

def test_untitled_section_uses_stored_ai_title_only_while_its_content_is_unchanged():
    meta = {"titles": {section_hash(INTRO): "도입", section_hash(TCP): "덮어쓰면 안 됨"}}
    assert section_titles(quiz_sections(BODY), meta) == ["도입", "TCP"]
    changed = quiz_sections("도입 문단을 고쳤다.\n\n# TCP\n연결을 맺는다.\n")
    assert section_titles(changed, meta) == ["본문", "TCP"]  # 내용이 바뀐 구간은 기존 '본문'으로 돌아간다
    assert section_titles(quiz_sections(BODY), None) == ["본문", "TCP"]  # 기존 글(메타 없음)


def test_heading_literally_named_bonmun_is_a_real_heading_not_an_untitled_section():
    sections = quiz_sections("# 본문\n내용\n")
    assert section_titles(sections, {"titles": {section_hash(sections[0]): "AI"}}) == ["본문"]


def H(text):
    return section_hash(text)


def sec(i, note_body, body=BODY):
    """점검 당시 구간(번호+지문)과 note 내용 지문을 함께 가진 분류(저장 요청 형태)."""
    return {"section": H(quiz_sections(body)[i]), "section_index": i, "body_hash": H(note_body)}


def new(title, note_body):
    return {"title": title, "body_hash": H(note_body)}


def test_build_meta_keeps_only_current_untitled_titles_and_existing_note_classification():
    comments = [{"id": "c1", "author": "me", "body": "연결 보충"}, {"id": "c2", "author": "me", "body": "다른 주제"},
                {"id": "c3", "author": "AI", "body": "AI 설명"}]
    meta = build_section_meta(BODY, comments,
                              {H(INTRO): " 도입 ", H(TCP): "헤딩 있음", "f" * 64: "옛 구간"},
                              {"c1": sec(1, "연결 보충"), "c2": new("[Note] 다른 주제", "다른 주제"),
                               "c3": new("[Note] AI", "AI 설명"), "gone": new("[Note] 없는 note", "x"),
                               "c4": {"section": "f" * 64, "section_index": 0, "body_hash": H("x")}})
    assert meta["titles"] == {H(INTRO): "도입"}
    assert set(meta["comments"]) == {"c1", "c2"}
    assert meta["comments"]["c1"] == {"section": H(TCP), "section_index": 1, "body_hash": H("연결 보충")}
    assert meta["comments"]["c2"]["title"] == "[Note] 다른 주제"


def test_comment_classification_resolves_to_section_or_note_title_and_drops_after_note_edit():
    comments = [{"id": "c1", "author": "me", "body": "연결 보충"}, {"id": "c2", "author": "me", "body": "다른 주제"}]
    post = {"body": BODY, "comments": comments,
            "section_meta": build_section_meta(BODY, comments, {H(INTRO): "도입"},
                                               {"c1": sec(0, "연결 보충"), "c2": new("[Note] 다른 주제", "다른 주제")})}
    assert comment_sections(post) == {"c1": {"section_index": 0, "section_title": "도입"},
                                      "c2": {"section_title": "[Note] 다른 주제"}}
    edited = {**post, "comments": [{**comments[0], "body": "고친 note"}, comments[1]]}
    assert comment_sections(edited) == {"c2": {"section_title": "[Note] 다른 주제"}}
    assert comment_sections({"body": BODY, "comments": comments}) == {}


# --- 독립 검토 P2 회귀 ----------------------------------------------------------

def test_p2_1_note_changed_after_review_is_not_reauthorized_with_save_time_hash():
    """점검 때 TCP 내용이던 c1이 저장 전에 UDP로 바뀌면 옛 분류를 버린다(저장 시점 지문으로 승인하지 않는다)."""
    now = [{"id": "c1", "author": "me", "body": "UDP 이야기"}]
    meta = build_section_meta(BODY, now, {}, {"c1": sec(1, "TCP 이야기"), "c2": new("[Note] x", "TCP 이야기")})
    assert meta["comments"] == {}
    # 점검 당시 지문이 없는 분류(이전 형식)도 승인하지 않는다
    assert build_section_meta(BODY, now, {}, {"c1": {"section": H(TCP), "section_index": 1}})["comments"] == {}


def test_p2_2_recheck_of_recent_notes_keeps_valid_classification_outside_reviewed_scope():
    store, rag = Mock(), Mock()
    notes = [{"id": f"c{i}", "author": "me", "body": f"note {i}"} for i in range(1, 12)]
    old = build_section_meta(BODY, notes, {}, {"c1": sec(1, "note 1"), "c2": sec(1, "note 2")})
    store.get.return_value = {"id": "p1", "section_meta": old, "comments": notes}
    store.update.side_effect = lambda pid, fields: {"id": pid, **fields}
    reviewed = [f"c{i}" for i in range(2, 12)]  # 점검은 최근 10개(c2~c11)만 보았다
    update_post(store, rag, "p1", {"title": "t", "body": BODY, "comment_sections": {"c3": sec(0, "note 3")},
                                   "reviewed_comment_ids": reviewed})
    saved = store.update.call_args.args[1]["section_meta"]["comments"]
    assert set(saved) == {"c1", "c3"}  # c1은 점검 밖이라 보존, c2는 점검했지만 분류 없음 → 명시적 해제
    assert saved["c1"]["section_index"] == 1


def test_p2_3_identical_sections_keep_the_reviewed_index_or_are_dropped():
    body = "# TCP\n같은 설명.\n# TCP\n같은 설명.\n"
    first, second = quiz_sections(body)
    assert first == second
    notes = [{"id": "c1", "author": "me", "body": "보충"}]
    meta = build_section_meta(body, notes, {}, {"c1": sec(0, "보충", body)})
    assert comment_sections({"body": body, "comments": notes, "section_meta": meta}) == {
        "c1": {"section_index": 0, "section_title": "TCP"}}
    # 저장된 번호의 구간 지문이 이제 다르면 다른 같은 내용 구간으로 옮기지 않고 버린다
    moved = "# 새 장\n다른 내용\n" + body
    assert comment_sections({"body": moved, "comments": notes, "section_meta": meta}) == {}

    chat = FakeChat(ai(comments=[{"id": "c1", "section_index": 0, "title": ""}]))
    [got] = EditorSuggester(chat).suggest("", body, [], notes)["comment_sections"]
    assert got["section_index"] == 0 and got["body_hash"] == H("보충")


def test_p2_4_fingerprint_changes_when_effective_note_classification_changes_by_note_id():
    meta = build_section_meta(BODY, [{"id": "c1", "author": "me", "body": "보충"}], {}, {"c1": sec(1, "보충")})
    old = {"id": "p", "title": "글", "body": BODY, "tags": [], "comments": [{"id": "c1", "author": "me", "body": "보충"}],
           "section_meta": meta}
    readded = {**old, "comments": [{"id": "c2", "author": "me", "body": "보충"}]}  # 지우고 같은 내용으로 다시 씀
    assert [c.get("section_index") for c in post_to_chunks(readded) if c["kind"] == "comment"] == [None]
    assert fingerprint(readded) != fingerprint(old)


# --- 입력 검증 ----------------------------------------------------------------

def test_post_validation_accepts_optional_section_fields_and_rejects_bad_shapes():
    base = {"title": "t", "body": "b"}
    note = {"title": "[Note] x", "body_hash": "b" * 64}
    ok = validate_post({**base, "section_titles": {"a" * 64: "도입"}, "comment_sections": {"c1": note},
                        "reviewed_comment_ids": ["c1", "c2"]})
    assert ok["section_titles"] == {"a" * 64: "도입"} and ok["comment_sections"] == {"c1": note}
    assert ok["reviewed_comment_ids"] == ["c1", "c2"]
    assert validate_post({**base, "comment_sections": {"c1": {"section": "a" * 64, "section_index": 0, "body_hash": "b" * 64}}})
    assert "section_titles" not in validate_post(base)
    for bad in ({"section_titles": ["도입"]}, {"section_titles": {"short": "도입"}}, {"section_titles": {"a" * 64: ""}},
                {"section_titles": {"a" * 64: "x" * 41}}, {"section_titles": {"a" * 64: "줄\n바꿈"}},
                {"comment_sections": {"c1": {"title": "접두사 없음", "body_hash": "b" * 64}}},
                {"comment_sections": {"c1": {"title": "[Note] x"}}},  # 점검 당시 note 지문 필수
                {"comment_sections": {"c1": {"section": "a" * 64, "body_hash": "b" * 64}}},  # 구간 번호 필수
                {"comment_sections": {"c1": {"section": "a" * 64, "section_index": True, "body_hash": "b" * 64}}},
                {"comment_sections": {"c1": {"section": "a" * 64, "section_index": 0, "title": "[Note] x", "body_hash": "b" * 64}}},
                {"comment_sections": {"c1": {"section": "nothex", "section_index": 0, "body_hash": "b" * 64}}},
                {"reviewed_comment_ids": "c1"}, {"reviewed_comment_ids": [1]}):
        try:
            validate_post({**base, **bad})
        except ValidationError:
            continue
        raise AssertionError(bad)


# --- 저장 서비스 ---------------------------------------------------------------

def test_create_stores_filtered_meta_and_update_without_section_fields_keeps_it():
    store, rag = Mock(), Mock()
    store.create.side_effect = lambda fields: {"id": "p1", **fields}
    create_post(store, rag, {"title": "t", "body": BODY, "section_titles": {section_hash(INTRO): "도입", "b" * 64: "x"}})
    saved = store.create.call_args.args[0]
    assert saved["section_meta"] == {"titles": {section_hash(INTRO): "도입"}, "comments": {}}
    assert "section_titles" not in saved

    store.update.side_effect = lambda pid, fields: {"id": pid, **fields}
    update_post(store, rag, "p1", {"title": "t", "body": BODY})
    assert "section_meta" not in store.update.call_args.args[1]  # 다시 점검하지 않은 수정은 기존 메타를 그대로 둔다

    store.get.return_value = {"id": "p1", "comments": [{"id": "c1", "author": "me", "body": "보충"}]}
    update_post(store, rag, "p1", {"title": "t", "body": BODY, "comment_sections": {"c1": new("[Note] 보충", "보충")}})
    assert store.update.call_args.args[1]["section_meta"]["comments"]["c1"]["title"] == "[Note] 보충"


def test_partial_update_keeps_other_meta_but_drops_classification_of_a_since_edited_note():
    store, rag = Mock(), Mock()
    old = build_section_meta(BODY, [{"id": "c1", "author": "me", "body": "옛 note"}], {section_hash(INTRO): "도입"},
                             {"c1": new("[Note] 옛", "옛 note")})
    store.get.return_value = {"id": "p1", "section_meta": old, "comments": [{"id": "c1", "author": "me", "body": "고친 note"}]}
    store.update.side_effect = lambda pid, fields: {"id": pid, **fields}
    update_post(store, rag, "p1", {"title": "t", "body": BODY, "section_titles": {section_hash(INTRO): "새 도입"}})
    assert store.update.call_args.args[1]["section_meta"] == {"titles": {section_hash(INTRO): "새 도입"}, "comments": {}}


def test_update_of_missing_post_with_section_fields_returns_none_without_saving():
    store, rag = Mock(), Mock()
    store.get.return_value = None
    assert update_post(store, rag, "nope", {"title": "t", "body": "b", "section_titles": {}}) is None
    store.update.assert_not_called()
    rag.post_changed.assert_not_called()


# --- RAG 조각·지문 ---------------------------------------------------------------

def test_rag_chunks_use_ai_titles_and_attach_classified_notes_without_changing_section_indices():
    comments = [{"id": "c1", "author": "me", "body": "연결 보충"}, {"id": "c2", "author": "me", "body": "다른 주제"},
                {"id": "c3", "author": "me", "body": "미분류"}]
    plain = {"id": "p", "title": "글", "body": BODY, "tags": [], "comments": comments}
    meta = build_section_meta(BODY, comments, {section_hash(INTRO): "도입"},
                              {"c1": sec(1, "연결 보충"), "c2": new("[Note] 다른 주제", "다른 주제")})
    chunks = post_to_chunks({**plain, "section_meta": meta})
    body = [c for c in chunks if c["kind"] == "body"]
    assert [(c["section_index"], c["section_title"]) for c in body] == [(0, "도입"), (1, "TCP")]
    by_text = {c["content"]: c for c in chunks if c["kind"] == "comment"}
    assert (by_text["연결 보충"]["section_index"], by_text["연결 보충"]["section_title"]) == (1, "TCP")
    assert "section_index" not in by_text["다른 주제"] and by_text["다른 주제"]["section_title"] == "[Note] 다른 주제"
    assert "구역: [Note] 다른 주제" in by_text["다른 주제"]["text"]
    assert "section_title" not in by_text["미분류"]
    # 메타 없는 기존 글의 지문은 그대로(불필요한 전체 재색인 방지), 메타가 생기면 바뀐다.
    assert [c["section_title"] for c in post_to_chunks(plain) if c["kind"] == "body"] == ["본문", "TCP"]
    assert fingerprint({**plain, "section_meta": {"titles": {}, "comments": {}}}) == fingerprint(plain)
    assert fingerprint({**plain, "section_meta": meta}) != fingerprint(plain)


def test_concept_rows_show_ai_titles_with_same_indices():
    sections = quiz_sections(BODY)
    rows = concept_board([], sections, "v", section_titles(sections, {"titles": {section_hash(INTRO): "도입"}}))["sections"]
    assert [(r["index"], r["title"]) for r in rows] == [(0, "도입"), (1, "TCP")]


# --- AI 점검 ------------------------------------------------------------------

def test_suggester_titles_only_untitled_sections_and_classifies_notes_with_note_prefix():
    chat = FakeChat(ai(sections=[{"index": 0, "title": "도입"}, {"index": 1, "title": "헤딩 구간"}],
                       comments=[{"id": "c1", "section_index": 1, "title": ""},
                                 {"id": "c2", "section_index": None, "title": "다른 주제"},
                                 {"id": "unknown", "section_index": None, "title": "x"}]))
    comments = [{"id": "c1", "author": "me", "body": "연결 보충"}, {"id": "c2", "author": "me", "body": "다른 주제"}]
    result = EditorSuggester(chat).suggest("", BODY, [], comments)
    assert result["sections"] == [{"index": 0, "hash": section_hash(INTRO), "title": "도입"}]
    assert result["comment_sections"] == [
        {"comment_id": "c1", "section": section_hash(TCP), "section_index": 1, "title": "TCP", "body_hash": H("연결 보충")},
        {"comment_id": "c2", "title": "[Note] 다른 주제", "body_hash": H("다른 주제")}]
    assert result["reviewed_comment_ids"] == ["c1", "c2"]
    prompt = chat.calls[0][1]
    assert '"index": 0' in prompt and '"c1"' in prompt and "구간" in chat.calls[0][0]


def test_invalid_or_missing_section_output_falls_back_without_losing_other_suggestions():
    for extra in ({}, {"sections": "bad", "comments": [{"id": 1}]}, {"sections": [{"index": 9, "title": "범위 밖"}]},
                  {"sections": [{"index": 0, "title": "x" * 41}]}):
        result = EditorSuggester(FakeChat(ai(**extra))).suggest("", BODY, [])
        assert result["title"] == "TCP" and result["sections"] == [] and result["comment_sections"] == []


def test_note_title_already_prefixed_is_not_doubled():
    chat = FakeChat(ai(comments=[{"id": "c1", "section_index": None, "title": "[Note] 보충"}]))
    result = EditorSuggester(chat).suggest("", BODY, [], [{"id": "c1", "author": "me", "body": "보충"}])
    assert result["comment_sections"] == [{"comment_id": "c1", "title": "[Note] 보충", "body_hash": H("보충")}]


# --- 실제 MongoDB API 흐름 -------------------------------------------------------

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")


@pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")
def test_api_saves_ai_section_titles_note_classification_and_falls_back_after_body_edit():
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True})
    client = app.test_client()
    try:
        post = client.post("/api/posts", json={"title": "t", "body": BODY,
                                               "section_titles": {section_hash(INTRO): "도입"}}).get_json()
        assert post["section_meta"]["titles"] == {section_hash(INTRO): "도입"}
        note = client.post(f"/api/posts/{post['id']}/comments", json={"body": "보충"}).get_json()
        # 다시 점검하지 않은 수정 저장은 메타를 지우지 않는다.
        assert client.put(f"/api/posts/{post['id']}", json={"title": "t2", "body": BODY}).get_json()["section_meta"]["titles"]
        saved = client.put(f"/api/posts/{post['id']}", json={
            "title": "t2", "body": BODY, "comment_sections": {note["id"]: new("[Note] 보충", "보충"), "ghost": new("[Note] x", "x")},
        }).get_json()
        assert list(saved["section_meta"]["comments"]) == [note["id"]]
        assert saved["section_meta"]["titles"] == {section_hash(INTRO): "도입"}  # 한쪽만 보내면 다른 쪽은 유지
        assert client.put(f"/api/posts/{post['id']}", json={"title": "t", "body": BODY, "section_titles": {"z": "x"}}).status_code == 400
        edited = client.put(f"/api/posts/{post['id']}", json={"title": "t", "body": "고친 도입.\n\n# TCP\n연결을 맺는다.\n",
                                                               "section_titles": {section_hash(INTRO): "도입"}}).get_json()
        assert edited["section_meta"]["titles"] == {}  # 바뀐 구간에 낡은 제목을 붙이지 않는다
    finally:
        mongo = app.extensions["mongo_client"]
        mongo.drop_database(db_name)
        mongo.close()
