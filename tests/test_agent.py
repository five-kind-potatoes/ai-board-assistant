"""Agent 분류·실행 정책: 모든 도구는 읽기 전용이고 결과·실패를 그대로 노출한다."""
from board.agent_api import run_agent, classify


class Client:
    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.replies[(method, path)]


def test_classify_uses_intent_not_bare_words():
    """검토 지적 3: '작성'·'중복' 단독 포함으로 의도를 바꾸지 않는다."""
    assert classify("TCP 공부 계획을 작성해줘") == "order"
    assert classify("TCP 중복 ACK가 무엇인지 설명해줘") == "question"
    assert classify("이 질문을 새 Notebook으로 올려도 될까?") == "duplicate"
    assert classify("TCP 노트를 어떻게 복습할까") == "method"


def test_method_reports_nested_summary_failure_but_keeps_advice(monkeypatch):
    """검토 지적 2: get_study_status의 요약 부분 실패를 답변·errors·log에 남기고 구간 조언은 유지한다."""
    from board import agent_api
    monkeypatch.setattr(agent_api, "get_study_status", lambda client, notebook_id=None: {"ok": True, "notebook": {
        "id": "a" * 24, "title": "TCP", "sections": [{"title": "연결", "level": "not_yet"}],
        "summary": {"available": False, "error": {"code": "summary_failed", "message": "요약 불가"}}}})
    result = run_agent("TCP 복습", "method", Client({}), notebook_id="a" * 24)
    assert "연결" in result["answer"] and "요약 불가" in result["answer"]
    assert result["errors"] == [{"tool": "get_study_status", "message": "요약 불가"}]
    assert result["log"] == [{"tool": "get_study_status", "status": "partial", "error": "요약 불가"}]


def test_classifies_five_requests():
    assert classify("Network 공부 순서 짜줘") == "order"
    assert classify("TCP 노트를 어떻게 복습할까") == "method"
    assert classify("프로세스 차이를 설명한 글 찾아줘") == "question"
    assert classify("이 질문 중복 글인지 확인해줘") == "duplicate"
    assert classify("제목과 Page Flags 추천해줘") == "writing"


def test_question_uses_grounded_rag_and_sources():
    client = Client({("POST", "/api/rag/ask"): (200, {"answer": "근거", "grounded": True,
                                                      "sources": [{"id": "a", "title": "TCP"}]})})
    result = run_agent("TCP 설명한 글 찾아줘", "question", client)
    assert result["answer"] == "근거" and result["sources"][0]["id"] == "a"
    assert result["tools"] == ["rag_ask"] and len(result["log"]) == 1
    assert client.calls == [("POST", "/api/rag/ask", {"question": "TCP 설명한 글 찾아줘"})]


STATUS_NOTES = {"notes": [
    {"id": "a", "title": "TCP 연결", "tags": ["Network"], "score": 30, "status": "review", "updated_after_check": False},
    {"id": "b", "title": "UDP", "tags": ["Network"], "score": 60, "status": "unchecked", "updated_after_check": False},
    {"id": "c", "title": "Mutex", "tags": ["OS"], "score": 40, "status": "unchecked", "updated_after_check": False}]}


def test_order_searches_matching_page_flag_not_body_keyword():
    """검토 지적 1: 질문 속 Page Flag는 search_notes(page_flags)로 찾는다(본문에 'Network'가 없어도)."""
    client = Client({("GET", "/api/study/status"): (200, STATUS_NOTES),
                     ("GET", "/api/posts/search?tag=Network&limit=10"): (200, {"posts": [
                         {"id": id, "title": title, "tags": ["Network"], "created_at": "2026-01-01", "comment_count": 0, "excerpt": ""}
                         for id, title in (("a", "TCP 연결"), ("b", "UDP"))], "total": 2})})
    result = run_agent("network 공부 순서를 짜 줘", "order", client)
    assert result["answer"].index("TCP 연결") < result["answer"].index("UDP") and "Mutex" not in result["answer"]
    assert result["tools"] == ["get_study_status", "search_notes"] and not result["errors"]
    assert [s["id"] for s in result["sources"]] == ["a", "b"]


def test_order_page_flag_match_needs_word_boundary_and_prefers_longest():
    """재검토 지적: 'iOS' 요청이 점수가 낮은 'OS' 범위로 바뀌면 안 된다(각자 정상 요청은 자기 범위)."""
    from board.agent_api import match_page_flag
    flags = [{"name": "OS"}, {"name": "iOS"}, {"name": "C"}, {"name": "C++"}, {"name": None}]
    assert match_page_flag("iOS 공부 순서를 짜 줘", flags) == "iOS"
    assert match_page_flag("os 공부 순서", flags) == "OS"
    assert match_page_flag("OS와 네트워크 순서", flags) == "OS"
    assert match_page_flag("macOS 순서", flags) is None
    assert match_page_flag("C++ 공부 순서", flags) == "C++"
    assert match_page_flag("Chrome 순서", flags) is None


def test_order_without_matching_page_flag_uses_overall_priority_without_search():
    client = Client({("GET", "/api/study/status"): (200, STATUS_NOTES)})
    result = run_agent("공부 순서 짜줘", "order", client)
    assert result["tools"] == ["get_study_status"] and [s["id"] for s in result["sources"]] == ["a", "b", "c"]
    assert "Page Flag" in result["answer"]


def test_method_uses_weak_sections_from_status(monkeypatch):
    from board import agent_api
    monkeypatch.setattr(agent_api, "get_study_status", lambda client, notebook_id=None: {"ok": True,
        "notebook": {"id": "a" * 24, "title": "TCP", "sections": [{"title": "연결", "level": "not_yet"}, {"title": "종료", "level": "understood"}]}})
    result = run_agent("TCP 어떻게 복습할까", "method", Client({}), notebook_id="a" * 24)
    assert "연결" in result["answer"] and "종료" not in result["answer"]
    assert "#/assistant/concepts/" in result["answer"] and result["tools"] == ["get_study_status"]


def test_duplicate_and_writing_do_not_claim_no_duplicates_when_search_fails():
    for kind in ("duplicate", "writing"):
        client = Client({("POST", "/api/rag/search"): (503, {"error": {"message": "검색 시간 초과"}})})
        result = run_agent("TCP 질문", kind, client)
        assert "검색 시간 초과" in result["answer"] and result["errors"]
        assert len(result["log"]) == 1 and result["tools"] == ["rag_search"]


def test_writing_suggests_title_and_flags_without_saving(monkeypatch):
    from board import agent_api
    monkeypatch.setattr(agent_api, "search_notes", lambda client, **kw: {"ok": True, "notebooks": [], "total": 0})
    client = Client({("POST", "/api/rag/search"): (200, {"results": [{"id": "a", "title": "TCP"}]}),
                     ("POST", "/api/editor/suggest"): (200, {"title": "연결 흐름", "tags": ["Network"]})})
    result = run_agent("TCP 질문 초안", "writing", client)
    assert "연결 흐름" in result["answer"] and "Network" in result["answer"]
    assert result["tools"] == ["rag_search", "search_notes", "editor_suggest"]
    assert all(method != "POST" or path != "/api/posts" for method, path, _ in client.calls)


def test_api_persists_redacted_execution_log(tmp_path):
    import json
    from board import create_app
    path = tmp_path / "agent.jsonl"
    app = create_app({"TESTING": True, "MONGO_DB_NAME": "unused_agent_log", "AGENT_LOG_PATH": str(path)})
    try:
        response = app.test_client().post("/api/agent/run", json={"question": "비밀 질문", "type": "question"})
        assert response.status_code == 200
        saved = json.loads(path.read_text())
        assert [(s["tool"], s["status"]) for s in saved["steps"]] == [
            (s["tool"], s["status"]) for s in response.get_json()["log"]]
        assert "비밀 질문" not in path.read_text()
    finally:
        app.extensions["mongo_client"].close()


def test_api_uses_same_app_rag_error_and_logs_failed_step(tmp_path):
    from board import create_app
    # 실행 로그를 저장소 instance/가 아닌 임시 폴더에 쓴다(실서비스 로그 오염 방지).
    app = create_app({"TESTING": True, "MONGO_DB_NAME": "unused_agent_read_only",
                      "AGENT_LOG_PATH": str(tmp_path / "agent.jsonl")})
    try:
        result = app.test_client().post("/api/agent/run", json={"question": "TCP 찾아줘", "type": "question"})
        assert result.status_code == 200
        data = result.get_json()
        assert data["tools"] == ["rag_ask"] and data["log"][0]["status"] == "error"
        assert "GEMINI_API_KEY" in data["answer"]
    finally:
        app.extensions["mongo_client"].close()


def test_bad_input_and_failed_rag_no_retry():
    client = Client({("POST", "/api/rag/ask"): (503, {"error": {"message": "AI 사용 불가"}})})
    result = run_agent("TCP 찾아줘", "question", client)
    assert result["errors"] and "AI 사용 불가" in result["answer"] and len(client.calls) == 1
    from board import create_app
    app = create_app({"TESTING": True, "MONGO_DB_NAME": "unused_agent_validation"})
    try:
        assert app.test_client().post("/api/agent/run", json={"question": " "}).status_code == 400
        assert app.test_client().post("/api/agent/run", json={"question": "a", "type": "unknown"}).status_code == 400
    finally:
        app.extensions["mongo_client"].close()
