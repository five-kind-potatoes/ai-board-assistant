"""Notebook·Sticky Memo 내용 요약(2026-12-16 검토 후속 1). 목차·통계·앞부분 발췌가 아니라 본문 전체와 Sticky Memo 전체를
게시판 AI chat(주입 경로)에 한 번 보내 요지를 받는다. 요청할 때만 만들고 저장하지 않는다.
fake LLM은 프롬프트의 실제 내용(비연결/연결, 뒤쪽 '최종 결론')에 따라 다른 요약을 내므로, 앞부분·목차만 넘기면 실패한다."""
import json
import os
import re
import uuid

import pytest

from board import create_app
from board.mcp_tools import BoardClient, get_study_status
from board.study import GuideUnavailable, StudyGuide
from test_mcp_tool import serve

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")
needs_mongo = pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")
FILLER = "검토 중. " * 40  # 160자를 넘겨 결론이 뒤에 오게 한다


class ContentChat:
    """요약 호출만 응답한다. 본문의 연결/비연결 여부와 Sticky Memo의 '최종 결론:' 문장을 그대로 요지로 돌려준다."""

    def __init__(self, reply=None):
        self.calls, self.reply = [], reply

    def generate(self, instruction, prompt):
        self.calls.append((instruction, prompt))
        if self.reply is not None:
            return self.reply
        assert "[학습 가이드:요약]" in instruction
        body = prompt.split("Sticky Memo(JSON):")[0]
        gist = "UDP는 비연결 전송이다." if "비연결" in body else "TCP는 연결을 맺고 전송한다." if "연결" in body else "기타"
        conclusion = re.search(r"최종 결론: ([^.\"]+)\.", prompt)
        return json.dumps({"notebook": gist, "sticky_memos": conclusion.group(1) if conclusion else ""}, ensure_ascii=False)


# --- StudyGuide.summarize 단위 ---

def test_summary_prompt_carries_whole_headingless_body_and_full_memos_and_returns_gist():
    chat = ContentChat()
    body = "도입 문장. " * 50 + "핵심: 비연결 전송이라 순서를 보장하지 않는다."  # 헤딩 없음, 요지는 끝에
    memos = [{"author": "me", "body": FILLER + "최종 결론: SYN 재전송은 새 연결이 아니다."}]
    result = StudyGuide(chat).summarize("전송 계층", body, memos)
    assert result == {"notebook": "UDP는 비연결 전송이다.", "sticky_memos": "SYN 재전송은 새 연결이 아니다"}
    _, prompt = chat.calls[0]
    assert "순서를 보장하지 않는다" in prompt and "SYN 재전송은 새 연결이 아니다" in prompt  # 뒤쪽까지 그대로 보낸다
    assert len(chat.calls) == 1


def test_same_title_and_length_but_different_body_gives_different_summary():
    tcp = StudyGuide(ContentChat()).summarize("전송", "연결형 3-way handshake", [])
    udp = StudyGuide(ContentChat()).summarize("전송", "비연결 데이터그램 전송", [])
    assert tcp["notebook"] != udp["notebook"] and tcp["sticky_memos"] is None and udp["sticky_memos"] is None


@pytest.mark.parametrize("reply", ["not json", json.dumps({"notebook": ""}), json.dumps({"notebook": "a", "sticky_memos": 3}),
                                   json.dumps({"notebook": "x" * 601, "sticky_memos": ""}),
                                   json.dumps({"notebook": "a", "sticky_memos": "", "extra": 1}),
                                   json.dumps({"notebook": "a", "sticky_memos": ""})])  # Sticky Memo가 있는데 빈 요약
def test_malformed_or_incomplete_summary_is_guide_unavailable(reply):
    with pytest.raises(GuideUnavailable):
        StudyGuide(ContentChat(reply)).summarize("t", "본문", [{"author": "me", "body": "메모"}])


def test_llm_exception_is_guide_unavailable():
    class Boom:
        def generate(self, *a):
            raise RuntimeError("quota")
    with pytest.raises(GuideUnavailable):
        StudyGuide(Boom()).summarize("t", "본문", [])


# --- HTTP + MCP ---

@pytest.fixture
def board():
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    chat = ContentChat()
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True, "RAG_CHAT": chat})
    server, base = serve(app)
    yield app, base, chat
    server.shutdown()
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


def summary_calls(chat):
    return [c for c in chat.calls if "[학습 가이드:요약]" in c[0]]


@needs_mongo
def test_summary_api_and_mcp_detail_use_full_content_once_and_overview_never_calls_ai(board):
    app, base, chat = board
    web = app.test_client()
    a = web.post("/api/posts", json={"title": "전송", "body": "연결형 3-way handshake", "tags": []}).get_json()
    web.post(f"/api/posts/{a['id']}/comments", json={"author": "me", "body": FILLER + "최종 결론: SYN 재전송은 새 연결이 아니다."})

    res = web.post(f"/api/study/concepts/{a['id']}/summary")
    assert res.status_code == 200
    data = res.get_json()
    assert data["notebook_summary"] == "TCP는 연결을 맺고 전송한다." and data["sticky_memo_summary"] == "SYN 재전송은 새 연결이 아니다"
    assert data["sticky_memo_count"] == 1 and data["generated_by"] == "ai"
    assert web.post("/api/study/concepts/" + "f" * 24 + "/summary").status_code == 404
    chat.calls.clear()

    overview = get_study_status(BoardClient(base))
    assert overview["ok"] is True and summary_calls(chat) == []  # 종합 조회는 AI 요약을 부르지 않는다

    detail = get_study_status(BoardClient(base), a["id"])
    summary = detail["notebook"]["summary"]
    assert summary == {"available": True, "generated_by": "ai", "notebook": "TCP는 연결을 맺고 전송한다.",
                       "sticky_memos": "SYN 재전송은 새 연결이 아니다"}
    assert len(summary_calls(chat)) == 1

    # 같은 제목·같은 길이로 본문만 바꾸면 요약이 바뀐다(목차·글자 수 요약이 아님).
    web.put(f"/api/posts/{a['id']}", json={"title": "전송", "body": "비연결 데이터그램만", "tags": []})
    assert get_study_status(BoardClient(base), a["id"])["notebook"]["summary"]["notebook"] == "UDP는 비연결 전송이다."


@needs_mongo
def test_summary_failure_is_503_and_mcp_detail_keeps_status_with_explicit_unavailable_summary(board):
    app, base, chat = board
    web = app.test_client()
    a = web.post("/api/posts", json={"title": "전송", "body": "연결형", "tags": []}).get_json()
    chat.reply = "형식 아님"
    res = web.post(f"/api/study/concepts/{a['id']}/summary")
    assert res.status_code == 503 and "요약" in res.get_json()["error"]["message"]
    detail = get_study_status(BoardClient(base), a["id"])
    assert detail["ok"] is True and detail["notebook"]["id"] == a["id"]
    summary = detail["notebook"]["summary"]
    assert summary["available"] is False and summary["error"]["code"] == "summary_failed"
    assert "notebook" not in summary  # 실패를 앞부분 발췌로 대신 채우지 않는다


def test_summary_api_without_ai_is_503(tmp_path):
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    res = app.test_client().post("/api/study/concepts/" + "a" * 24 + "/summary")
    assert res.status_code == 503 and "GEMINI_API_KEY" in res.get_json()["error"]["message"]
