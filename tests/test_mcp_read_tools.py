"""MCP 읽기 도구 2개(2026-12-16 요청 3·4): search_notes(키워드·Page Flags·기간)와 get_study_status(Page Flags별·Notebook별
학습 상태 + 고른 Notebook과 Sticky Memo 요약). 둘 다 실행 중인 게시판 서버 HTTP만 부르고 Mongo·Chroma를 직접 열지 않는다.
실호출: 실제 Flask 서버(진짜 HTTP) + MCP 프로토콜(메모리 세션). 실패 경로: 요청을 기록하는 가짜 HTTP 서버."""
import json
import logging
import uuid

import anyio
import pytest

from board import create_app
from board.mcp_server import build_server
from board.mcp_tools import BoardClient, get_study_status, search_notes
from board.study import RECORD_GOAL, note_version
from test_mcp_tool import TEST_MONGO_URI, Stub, needs_mongo, serve


def call(client, name, *arguments):
    from mcp.shared.memory import create_connected_server_and_client_session
    server = build_server(client)

    async def run():
        async with create_connected_server_and_client_session(server._mcp_server) as session:
            tools = (await session.list_tools()).tools
            return tools, [await session.call_tool(name, a) for a in arguments]

    return anyio.run(run)


@pytest.fixture
def board():
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True})
    server, base = serve(app)
    yield app, base
    server.shutdown()
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


def make(web, title, body, tags=()):
    return web.post("/api/posts", json={"title": title, "body": body, "tags": list(tags)}).get_json()


@needs_mongo
def test_search_notes_over_protocol_uses_server_search_with_flags_and_logs_without_keyword(board, caplog):
    app, base = board
    web = app.test_client()
    tcp = make(web, "TCP 연결", "3-way handshake 설명", ["Network"])
    make(web, "UDP", "handshake 없음", ["Transport"])
    with caplog.at_level(logging.INFO, logger="board.mcp"):
        tools, (found, bad, empty) = call(BoardClient(base), "search_notes",
                                          {"keyword": "handshake", "page_flags": ["Network"]},
                                          {"date_from": "2026-12-31", "date_to": "2026-12-01"}, {})
    names = {t.name for t in tools}
    assert {"save_markdown_note", "search_notes", "get_study_status"} <= names
    data = json.loads(found.content[0].text)
    assert found.isError is False and data["ok"] is True and data["total"] == 1
    note = data["notebooks"][0]
    assert (note["id"], note["title"], note["page_flags"], note["sticky_memo_count"]) == (tcp["id"], "TCP 연결", ["Network"], 0)
    assert "handshake" in note["excerpt"]
    assert bad.isError is True and "invalid_input" in bad.content[0].text
    assert empty.isError is True and "invalid_input" in empty.content[0].text  # 조건 없는 전체 덤프는 받지 않는다
    log = [r.getMessage() for r in caplog.records if r.name == "board.mcp"]
    assert any("tool=search_notes" in m and "status=ok" in m and "results=1" in m for m in log)
    assert any("tool=search_notes" in m and "invalid_input" in m for m in log)
    assert not any("handshake" in m for m in log)  # 검색어 내용은 로그에 남기지 않는다


@needs_mongo
def test_get_study_status_groups_by_page_flags_and_summarizes_notebook_with_sticky_memos(board):
    app, base = board
    web = app.test_client()
    tcp = make(web, "TCP 연결", "## 2.2 3-way handshake\nSYN, SYN-ACK, ACK\n\n## 종료\nFIN 교환", ["Network", "TCP"])
    udp = make(web, "UDP", "비연결", ["Network"])
    plain = make(web, "메모", "Page Flags 없는 Notebook", [])
    web.post(f"/api/posts/{tcp['id']}/comments", json={"author": "me", "body": "SYN flood도 같이 보기"})
    post = app.extensions["post_store"].get(tcp["id"])
    app.extensions["study_store"].add_check({"post_id": tcp["id"], "goal": RECORD_GOAL, "question": "q", "answer": "a",
                                             "verdict": "not_yet", "feedback": "f", "section_index": 0,
                                             "section_total": 2, "section_title": "2.2 3-way handshake",
                                             "note_version": note_version(post["title"], post["body"])})

    overview = get_study_status(BoardClient(base))
    assert overview["ok"] is True and "notebook" not in overview
    assert overview["overall"]["notebooks"] == 3
    flags = {f["name"]: f for f in overview["page_flags"]}
    assert flags["TCP"]["notebooks"] == 1 and flags["TCP"]["average_score"] == 35  # 구간 (20 + 50) / 2
    assert flags["Network"]["notebooks"] == 2 and flags["Network"]["average_score"] == 42.5
    assert flags[None]["label"] == "Page Flags 없음" and flags[None]["notebooks"] == 1
    assert [f["name"] for f in overview["page_flags"]][0] == "TCP"  # 평균 낮은 Page Flag부터
    rows = {n["id"]: n for n in overview["notebooks"]}
    assert rows[tcp["id"]]["status_label"] == "다시 볼 것" and rows[udp["id"]]["status_label"] == "미확인"
    assert overview["next"]["id"] == tcp["id"] and overview["next"]["advice"]
    assert any("TCP" in line for line in overview["guide"])

    detail = get_study_status(BoardClient(base), tcp["id"])
    nb = detail["notebook"]
    assert nb["id"] == tcp["id"] and nb["page_flags"] == ["Network", "TCP"]
    assert [s["title"] for s in nb["sections"]] == ["3-way handshake", "종료"]  # 목차 번호 없이
    assert nb["sections"][0]["level_label"] == "아직 아님" and nb["sections"][1]["level_label"] == "미완료"
    assert nb["sticky_memo_count"] == 1 and nb["sticky_memos"][0]["excerpt"] == "SYN flood도 같이 보기"
    # AI가 꺼진 서버: 상태는 그대로 주고 요약은 '없음'을 명시한다(내용 요약 계약은 test_notebook_summary.py).
    assert nb["summary"]["available"] is False and nb["summary"]["error"]["code"] == "summary_failed"
    assert plain["id"] in rows


@needs_mongo
def test_get_study_status_validates_id_and_reports_missing_notebook(board):
    app, base = board
    _, (bad, missing) = call(BoardClient(base), "get_study_status", {"notebook_id": "../x"}, {"notebook_id": "f" * 24})
    assert bad.isError is True and "invalid_input" in bad.content[0].text
    assert missing.isError is True and "not_found" in missing.content[0].text


# --- 실패 경로(가짜 HTTP 서버) ---

@pytest.mark.parametrize("arguments", [
    {"keyword": "  "}, {"keyword": "x" * 101}, {"keyword": 3}, {"page_flags": "Network"}, {"page_flags": ["a", "b", "c", "d"]},
    {"page_flags": [""]}, {"page_flags": ["x" * 31]}, {"date_from": "2026/12/01"}, {"date_from": "2026-02-30"},
    {"date_from": "2026-12-02", "date_to": "2026-12-01"}, {"keyword": "a", "limit": 0}, {"keyword": "a", "limit": 51},
    {"keyword": "a", "limit": True}, {"keyword": "a", "limit": "5"}, {"keyword": "a", "limit": 5.0}, {}])
def test_search_notes_rejects_bad_input_before_any_request(arguments):
    stub = Stub({})
    try:
        result = search_notes(BoardClient(stub.base), **arguments)
        assert result["ok"] is False and result["error"]["code"] == "invalid_input" and stub.requests == []
    finally:
        stub.close()


@needs_mongo
@pytest.mark.parametrize("limit", [True, False, "5", 5.0])
def test_search_notes_protocol_rejects_non_integer_limit_before_coercion_and_logs(board, limit, caplog):
    """검토 후속 3: SDK가 true→1, "5"→5로 바꾸기 전에 거부하고 board.mcp 로그를 남긴다. 정수는 그대로 통과."""
    app, base = board
    make(app.test_client(), "TCP 연결", "handshake", ["Network"])
    with caplog.at_level(logging.INFO, logger="board.mcp"):
        _, (bad, good) = call(BoardClient(base), "search_notes", {"keyword": "TCP", "limit": limit},
                              {"keyword": "TCP", "limit": 1})
    assert bad.isError is True and "invalid_input" in bad.content[0].text
    assert good.isError is False and json.loads(good.content[0].text)["total"] == 1
    assert any("tool=search_notes" in r.getMessage() and "invalid_input" in r.getMessage()
               for r in caplog.records if r.name == "board.mcp")


@needs_mongo
def test_search_notes_protocol_schema_still_declares_integer_limit(board):
    _, base = board
    tools, _ = call(BoardClient(base), "search_notes")
    schema = next(t for t in tools if t.name == "search_notes").inputSchema["properties"]["limit"]
    assert schema["type"] == "integer" and schema["minimum"] == 1 and schema["maximum"] == 50 and schema["default"] == 10


def test_search_notes_sends_encoded_query_and_maps_server_errors():
    stub = Stub({("GET", "/api/posts/search?q=a%2Bb+c&tag=C%2CC%2B%2B&from=2026-12-01&to=2026-12-02&limit=5"):
                 (200, {"total": 0, "posts": []}, 0)})
    try:
        result = search_notes(BoardClient(stub.base), keyword="a+b c", page_flags=["C,C++"], date_from="2026-12-01",
                              date_to="2026-12-02", limit=5)
        assert result == {"ok": True, "total": 0, "notebooks": []}
    finally:
        stub.close()
    for status, code in [(400, "invalid_input"), (503, "search_failed")]:
        stub = Stub({("GET", "/api/posts/search?q=a&limit=10"): (status, {"error": {"message": "서버 메시지"}}, 0)})
        try:
            result = search_notes(BoardClient(stub.base), keyword="a")
            assert result["ok"] is False and result["error"]["code"] == code and "서버 메시지" in result["error"]["message"]
        finally:
            stub.close()


def test_read_tools_report_unreachable_server_and_timeout():
    stub = Stub({})
    base = stub.base
    stub.close()
    assert search_notes(BoardClient(base), keyword="a")["error"]["code"] == "server_unavailable"
    assert get_study_status(BoardClient(base))["error"]["code"] == "server_unavailable"
    slow = Stub({("GET", "/api/study/status"): (200, {"notes": []}, 2)})
    try:
        assert get_study_status(BoardClient(slow.base, timeout=0.3))["error"]["code"] == "timeout"
    finally:
        slow.close()


def test_get_study_status_malformed_server_response_is_error_not_crash():
    stub = Stub({("GET", "/api/study/status"): (200, {"unexpected": 1}, 0)})
    try:
        result = get_study_status(BoardClient(stub.base))
        assert result["ok"] is False and result["error"]["code"] == "status_failed"
    finally:
        stub.close()
