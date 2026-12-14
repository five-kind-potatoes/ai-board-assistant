"""AI 일반 설명을 현재 글과 비교해 저장 전 Markdown note로 가공한다."""
import json
from unittest.mock import Mock

import pytest

from board import create_app
from board.rendering import render_markdown

POST_ID = "a" * 24


def app_with(reply, body="## 연결 수립\n\nSYN → SYN-ACK → ACK", matches=None):
    chat = Mock()
    chat.generate.side_effect = [json.dumps(reply, ensure_ascii=False),
                                 json.dumps({"matches": matches or []}, ensure_ascii=False)]
    app = create_app({"TESTING": True, "MONGO_URI": "mongodb://127.0.0.1:1", "RAG_CHAT": chat})
    store = Mock()
    store.get.return_value = {"id": POST_ID, "title": "TCP", "body": body, "comments": []}
    app.extensions["post_store"] = store
    return app, chat, store


def request(app, **payload):
    return app.test_client().post("/api/explain/note-draft", json={
        "post_id": POST_ID, "question": "TCP 연결은 어떻게 만들지?", "answer": "SYN → SYN-ACK → ACK", **payload})


def test_draft_summarizes_answer_as_markdown_without_qa_and_references_existing_section():
    app, chat, store = app_with({"title": "TCP 연결 수립", "points": ["세 단계로 연결을 수립한다."]},
                                matches=[{"point_index": 0, "excerpt": "SYN → SYN-ACK → ACK"}])
    res = request(app)
    assert res.status_code == 200
    note = res.get_json()["note"]
    assert note.startswith("### TCP 연결 수립\n\n")
    assert "- 세 단계로 연결을 수립한다. — 본문의 **「연결 수립」 절**" in note
    assert "Q:" not in note and "A :" not in note
    assert res.get_json()["note_html"] == render_markdown(note)
    store.get.assert_called_once_with(POST_ID)
    assert chat.generate.call_count == 2
    summary_instruction, summary_prompt = chat.generate.call_args_list[0].args
    match_instruction, match_prompt = chat.generate.call_args_list[1].args
    assert "요약" in summary_instruction and "동일" in match_instruction
    assert "질문: TCP 연결은 어떻게 만들지?" in summary_prompt
    assert "답변: SYN → SYN-ACK → ACK" in summary_prompt
    assert "본문:" not in summary_prompt
    assert "본문: ## 연결 수립" in match_prompt
    assert "comments" not in match_prompt
    assert store.add_comment.call_count == 0


def test_draft_without_duplicate_saves_only_summary():
    app, _, _ = app_with({"title": "핸드셰이크", "points": ["SYN으로 연결을 시작한다."]},
                           body="본문은 윈도우 크기를 다룬다.")
    res = request(app)
    assert res.status_code == 200
    assert res.get_json()["note"] == "### 핸드셰이크\n\n- SYN으로 연결을 시작한다."


def test_draft_without_heading_points_to_original_line():
    app, _, _ = app_with({"title": "핸드셰이크", "points": ["세 단계로 연결을 수립한다."]},
                           body="서론\nSYN → SYN-ACK → ACK",
                           matches=[{"point_index": 0, "excerpt": "SYN → SYN-ACK → ACK"}])
    res = request(app)
    assert res.status_code == 200
    assert "본문의 **2행**" in res.get_json()["note"]


@pytest.mark.parametrize("excerpt", ["본문에 없는 문장입니다", "짧음"])
def test_draft_does_not_claim_unverified_location(excerpt):
    app, _, store = app_with({"title": "핸드셰이크", "points": ["세 단계로 연결을 수립한다."]},
                              matches=[{"point_index": 0, "excerpt": excerpt}])
    res = request(app)
    assert res.status_code == 503 and "초안을" in res.get_json()["error"]["message"]
    store.add_comment.assert_not_called()


@pytest.mark.parametrize("payload", [
    {"post_id": ""}, {"post_id": 12}, {"question": " "}, {"answer": " "},
    {"answer": "x" * 5001}, {"body": "가짜 본문"},
])
def test_draft_rejects_invalid_input_before_reading_post(payload):
    app, chat, store = app_with({"title": "t", "points": ["p"]})
    assert request(app, **payload).status_code == 400
    store.get.assert_not_called()
    chat.generate.assert_not_called()


def test_draft_missing_post_or_llm_failure_does_not_persist():
    app, chat, store = app_with({"title": "t", "points": ["p"]})
    store.get.return_value = None
    assert request(app).status_code == 404
    chat.generate.assert_not_called()
    store.get.return_value = {"body": "본문"}
    chat.generate.side_effect = RuntimeError("provider")
    assert request(app).status_code == 503
    store.add_comment.assert_not_called()


def test_draft_escapes_generated_markdown_controls_in_title_and_points():
    app, _, _ = app_with({"title": "TCP [링크](javascript:alert(1))", "points": ["[링크](javascript:alert(1))는 링크가 아니다."]})
    res = request(app)
    assert res.status_code == 200
    note = res.get_json()["note"]
    assert "\\[링크\\]\\(javascript:alert\\(1\\)\\)" in note
    assert "<a " not in res.get_json()["note_html"]


def test_summary_never_sees_post_body_and_duplicate_check_cannot_add_new_points():
    body = "## 구성 요소\n\n문장 임베딩, Chunking, Top-k 검색은 본문에 있다."
    app, chat, _ = app_with({"title": "RAG가 필요한 경우", "points": ["최신 정보와 출처 확인에 유리하다."]}, body=body)
    chat.generate.side_effect = [
        json.dumps({"title": "RAG가 필요한 경우", "points": ["최신 정보와 출처 확인에 유리하다."]}, ensure_ascii=False),
        json.dumps({"matches": []}, ensure_ascii=False),
    ]
    res = request(app, question="RAG는 불필요한가?", answer="RAG는 최신 정보와 출처 확인에 유리하다.")
    assert res.status_code == 200
    assert res.get_json()["note"] == "### RAG가 필요한 경우\n\n- 최신 정보와 출처 확인에 유리하다."
    assert chat.generate.call_count == 2
    summary_prompt = chat.generate.call_args_list[0].args[1]
    match_prompt = chat.generate.call_args_list[1].args[1]
    assert body not in summary_prompt and "문장 임베딩" not in summary_prompt
    assert "답변: RAG는 최신 정보와 출처 확인에 유리하다." in summary_prompt
    assert body in match_prompt and "최신 정보와 출처 확인에 유리하다." in match_prompt


def test_duplicate_check_only_marks_matched_point_and_preserves_unmatched_summary():
    app, _, _ = app_with({"title": "RAG 선택", "points": ["최신 정보에 유리하다.", "출처를 확인할 수 있다."]},
                           body="## 최신 정보\n\n업데이트된 자료를 검색하여 최신 정보에 답한다.",
                           matches=[{"point_index": 0, "excerpt": "업데이트된 자료를 검색하여 최신 정보에 답한다."}])
    res = request(app)
    assert res.status_code == 200
    note = res.get_json()["note"]
    assert "- 최신 정보에 유리하다. — 본문의 **「최신 정보」 절**" in note
    assert "- 출처를 확인할 수 있다." in note
    assert note.count("본문의") == 1


def test_duplicate_check_cannot_replace_summary_with_new_content():
    app, chat, _ = app_with({"title": "RAG 선택", "points": ["최신 정보에 유리하다."]})
    chat.generate.side_effect = [json.dumps({"title": "RAG 선택", "points": ["최신 정보에 유리하다."]}),
                                 json.dumps({"matches": [], "points": ["문장 임베딩과 Top-k 구현"]})]
    res = request(app)
    assert res.status_code == 503
    assert chat.generate.call_count == 2


def test_empty_post_body_does_not_need_duplicate_check():
    app, chat, _ = app_with({"title": "RAG 선택", "points": ["최신 정보에 유리하다."]}, body=" ")
    assert request(app).status_code == 200
    chat.generate.assert_called_once()
