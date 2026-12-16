"""Agent 생각→행동→판단 루프(2026-12-16 사용자 결정: 키워드 분류·요청 유형 제거).
LLM이 매 단계 JSON으로 생각·판단·행동(읽기 도구 1개 또는 최종 답)을 내고, 서버가 도구를 실행해 관찰 결과를 다음 단계에 넘긴다.
도구 최대 3회, LLM 최대 4회, 같은 도구·입력 재호출 금지, 링크는 이번 실행의 도구 결과에 나온 Notebook ID로만 만든다.
가짜 LLM·가짜 HTTP만 쓴다."""
import json

import pytest

from board.agent_api import MAX_LLM, MAX_TOOLS, run_agent

A, B, C = "a" * 24, "b" * 24, "c" * 24


class Client:
    def __init__(self, replies):
        self.replies = {("GET", "/api/graph/links"): GRAPH_OFF, **replies}  # 연결선 정보는 따로 주지 않으면 꺼짐
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.replies[(method, path)]


class Chat:
    """정해 둔 응답을 차례로 돌려주고 받은 프롬프트를 기록한다. dict는 JSON으로, 예외는 던진다."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def generate(self, instruction, prompt):
        self.prompts.append(prompt)
        self.instruction = instruction
        reply = self.replies.pop(0) if self.replies else {"thought": "끝", "judgment": "", "action": "final",
                                                          "answer": "마무리", "notebook_ids": []}
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)


def tool_calls(client):
    """도구 실행 수: get_study_status가 함께 읽는 그래프 보조 요청은 따로 세지 않는다."""
    return [c for c in client.calls if c[1] != "/api/graph/links"]


def step(action, judgment="", thought="생각", **input):
    return {"thought": thought, "judgment": judgment, "action": action, "input": input}


def final(answer, ids=(), judgment="충분하다"):
    return {"thought": "답을 정리한다", "judgment": judgment, "action": "final", "answer": answer, "notebook_ids": list(ids)}


def row(id, title, tags, score, status):
    return {"id": id, "title": title, "tags": tags, "score": score, "status": status, "updated_after_check": False}


STATUS = (200, {"notes": [row(A, "TCP 연결", ["Network"], 20, "review"), row(B, "UDP", ["Network"], 50, "unchecked"),
                          row(C, "Mutex", ["OS"], 80, "checked")]})
CONCEPT_A = (200, {"concept": {"id": A, "title": "TCP 연결", "score": 20, "status": "review"},
                   "sections": [{"index": 0, "title": "연결 수립", "score": 20, "answered": 1, "level": "not_yet"},
                                {"index": 1, "title": "종료", "score": 90, "answered": 2, "level": "understood"}]})
GRAPH_OFF = (503, {"error": {"message": "AI 추천 연결이 꺼져 있습니다."}})
GRAPH = (200, {"links": [{"source": A, "target": B, "score": 0.9}, {"source": A, "target": C, "score": 0.8}],
               "min_score": 0.77, "vector_post_ids": [A, B, C]})
BRIEF_OK = (200, {"answer": "TCP는 SYN, SYN-ACK, ACK로 연결합니다.", "grounded": True,
                  "sources": [{"id": A, "title": "TCP 연결", "section": "연결 수립"}]})


def test_loop_passes_each_observation_to_the_next_judgment_and_links_only_observed_ids():
    chat = Chat(step("get_study_status"),
                step("study_concept", judgment="TCP 연결 점수가 가장 낮다", id=A),
                final("「TCP 연결」의 연결 수립 구간부터 다시 읽고 퀴즈로 확인하세요.", [A, "d" * 24], judgment="약한 구간을 찾았다"))
    client = Client({("GET", "/api/study/status"): STATUS, ("GET", f"/api/study/concepts/{A}"): CONCEPT_A})
    result = run_agent("어떤 공부를 시작해볼까", client, chat)
    assert len(chat.prompts) == 3
    assert "어떤 공부를 시작해볼까" in chat.prompts[0] and "TCP 연결" not in chat.prompts[0]
    assert "TCP 연결" in chat.prompts[1] and A in chat.prompts[1] and "다시 볼 것" in chat.prompts[1]  # 상태 관찰을 다음 판단에
    assert "연결 수립" in chat.prompts[2] and "아직 아님" in chat.prompts[2]  # 구간 관찰도 다음 판단에
    assert result["answer"].startswith("「TCP 연결」의 연결 수립")
    assert result["tools"] == ["get_study_status", "study_concept"] and result["stopped"] == "final"
    steps = result["steps"]
    assert [s["action"] for s in steps] == ["get_study_status", "study_concept", "final"]
    assert steps[0]["judgment"] == "TCP 연결 점수가 가장 낮다" and steps[1]["judgment"] == "약한 구간을 찾았다"
    assert steps[1]["input"] == {"id": A} and steps[1]["status"] == "ok" and "연결 수립" in steps[1]["observation"]
    assert [s["id"] for s in result["sources"]] == [A]  # LLM이 쓴 관찰 밖 ID(d...)는 버린다
    assert result["actions"] == [{"label": "바로 학습하러 가기: 「TCP 연결」", "href": f"#/assistant/concepts/{A}", "primary": True}]
    assert result["grounded"] is True


def test_only_the_most_relevant_notebook_becomes_the_single_action_and_others_stay_as_sources():
    chat = Chat(step("get_study_status"), final("- 연결 수립부터 보세요.", [B, A, C]))
    result = run_agent("q", Client({("GET", "/api/study/status"): STATUS}), chat)
    assert [s["id"] for s in result["sources"]] == [B, A, C]  # 답변 근거는 유지
    assert result["actions"] == [{"label": "바로 학습하러 가기: 「UDP」", "href": f"#/assistant/concepts/{B}", "primary": True}]


def test_instruction_asks_for_short_bullet_answer_and_orders_ids_by_single_action():
    chat = Chat(final("- 끝"))
    run_agent("q", Client({}), chat)
    assert "평문" not in chat.instruction
    assert "줄마다 \"- \"로 시작하는 짧은 불렛" in chat.instruction
    assert "첫 번째 id가 '바로 학습하러 가기' 버튼 하나" in chat.instruction


def test_status_observation_carries_graph_link_counts_and_basis_to_the_next_judgment():
    chat = Chat(step("get_study_status"), final("- 「TCP 연결」부터", [A]))
    run_agent("q", Client({("GET", "/api/study/status"): STATUS, ("GET", "/api/graph/links"): GRAPH}), chat)
    data = json.loads(chat.prompts[1].split("관찰 데이터: ", 1)[1].split("\n", 1)[0])
    rows = {n["id"]: (n["score"], n["graph_links"], n["graph_status"]) for n in data["notebooks_by_priority"]}
    assert rows == {A: (20, 2, "ok"), B: (50, 1, "ok"), C: (80, 1, "ok")}  # 점수·상태와 함께 실제 연결 수가 도달
    assert data["graph"]["available"] is True and "유사도" in data["graph"]["basis"]


def test_status_observation_with_twenty_long_notebooks_reaches_the_prompt_uncut():
    ids = [f"{i:024x}" for i in range(30)]
    rows = [row(i, f"네트워크 개념 정리 {k}번 — TCP 흐름 제어와 혼잡 제어", ["Network", "OS", "면접"], 40 + k, "review")
            for k, i in enumerate(ids)]
    graph = (200, {"links": [{"source": ids[0], "target": i, "score": 0.8} for i in ids[1:]], "min_score": 0.77,
                   "vector_post_ids": ids})
    chat = Chat(step("get_study_status"), final("- 끝"))
    run_agent("q", Client({("GET", "/api/study/status"): (200, {"notes": rows}), ("GET", "/api/graph/links"): graph}), chat)
    data = json.loads(chat.prompts[1].split("관찰 데이터: ", 1)[1].split("\n", 1)[0])  # 잘리면 JSON이 깨진다
    assert len(data["notebooks_by_priority"]) == 20 and data["notebooks_by_priority"][-1]["graph_links"] == 1


def test_status_observation_marks_unavailable_graph_instead_of_zero_links():
    chat = Chat(step("get_study_status"), final("- 끝"))
    run_agent("q", Client({("GET", "/api/study/status"): STATUS}), chat)
    data = json.loads(chat.prompts[1].split("관찰 데이터: ", 1)[1].split("\n", 1)[0])
    assert data["graph"]["available"] is False
    assert {(n["graph_links"], n["graph_status"]) for n in data["notebooks_by_priority"]} == {(None, "unavailable")}


def test_instruction_weighs_level_purpose_relevance_and_links_qualitatively_without_overclaiming():
    chat = Chat(final("- 끝"))
    run_agent("q", Client({}), chat)
    text = chat.instruction
    for phrase in ("학습 정도", "목적", "남은 시간", "관련성", "graph_links", "질적으로", "공식처럼 가중하지 않는다",
                   "본문 내용 유사도", "출제", "0개가 아니라 연결 정보 없음", "24자리 id를 쓰지 않는다", "화면이 따로 보여 준다"):
        assert phrase in text, phrase
    assert "덮고 설명하기 → 그 구간 퀴즈)을 불렛" not in text  # 범용 학습 팁을 답 본문에 요구하지 않는다
    assert "숙달 증명이 아니라는 불렛" not in text


def test_raw_notebook_ids_never_reach_the_user_facing_answer():
    chat = Chat(step("get_study_status"),
                final(f"- 「TCP 연결」({A})부터 보세요.\n- 다음은 {B} 입니다.\n- id: {C}\n- 모르는 {'d' * 24}", [A]))
    result = run_agent("q", Client({("GET", "/api/study/status"): STATUS}), chat)
    assert "a" * 24 not in result["answer"] and B not in result["answer"] and C not in result["answer"] and "d" * 24 not in result["answer"]
    assert result["answer"].split("\n") == ["- 「TCP 연결」부터 보세요.", "- 다음은 「UDP」 입니다.", "- 「Mutex」", "- 모르는 Notebook"]


def test_question_like_request_uses_rag_brief_and_links_its_sources_as_notebook_pages():
    chat = Chat(step("rag_brief", question="3-way handshake"), final("TCP는 SYN, SYN-ACK, ACK로 연결합니다.", [A]))
    result = run_agent("3-way handshake가 뭐야?", Client({("POST", "/api/rag/brief"): BRIEF_OK}), chat)
    assert "근거 있음" in chat.prompts[1] and "SYN-ACK" in chat.prompts[1]
    assert result["actions"] == [{"label": "Notebook 바로 읽으러 가기: 「TCP 연결」", "href": f"#/posts/{A}", "primary": True}]


def test_ungrounded_answer_without_observed_ids_is_marked_and_has_no_links():
    chat = Chat(step("rag_brief", question="김치찌개"), final("근거 부족: Notebook에 관련 내용이 없습니다.", [A]))
    result = run_agent("김치찌개", Client({("POST", "/api/rag/brief"): (200, {"answer": "", "grounded": False, "sources": []})}), chat)
    assert result["grounded"] is False and result["actions"] == [] and result["sources"] == []


def test_same_tool_and_input_twice_is_rejected_without_executing():
    chat = Chat(step("get_study_status"), step("get_study_status"), final("끝", [A]))
    client = Client({("GET", "/api/study/status"): STATUS})
    result = run_agent("q", client, chat)
    assert len(tool_calls(client)) == 1 and result["steps"][1]["status"] == "rejected"
    assert "같은 도구" in result["steps"][1]["observation"] and "같은 도구" in chat.prompts[2]


def test_tool_limit_rejects_further_tools():
    chat = Chat(step("get_study_status"), step("study_concept", id=A), step("study_concept", id=B),
                step("rag_brief", question="x"))
    client = Client({("GET", "/api/study/status"): STATUS, ("GET", f"/api/study/concepts/{A}"): CONCEPT_A,
                     ("GET", f"/api/study/concepts/{B}"): CONCEPT_A, ("POST", "/api/rag/brief"): BRIEF_OK})
    result = run_agent("q", client, chat)
    assert MAX_TOOLS == 3 and len(tool_calls(client)) == 3 and result["steps"][3]["status"] == "rejected"


def test_llm_limit_stops_with_evidence_so_far_and_never_loops():
    chat = Chat(*[step("rag_brief", question=f"q{i}") for i in range(10)])
    result = run_agent("q", Client({("POST", "/api/rag/brief"): BRIEF_OK}), chat)
    assert MAX_LLM == 4 and len(chat.prompts) == MAX_LLM and result["stopped"] == "llm_limit"
    assert "단계 한도" in result["answer"] and [s["id"] for s in result["sources"]] == [A]


@pytest.mark.parametrize("bad, expected", [
    ("생각만 하고 JSON이 아님", "형식"),
    ({"thought": "t", "judgment": "", "action": "delete_post", "input": {}}, "알 수 없는 도구"),
    ({"thought": "t", "judgment": "", "action": "study_concept", "input": {"id": A}}, "이번 실행"),  # 관찰된 적 없는 ID
    ({"thought": "t", "judgment": "", "action": "study_concept", "input": {"id": "../x"}}, "인자"),
    ({"thought": "t", "judgment": "", "action": "rag_brief", "input": {"question": ""}}, "인자"),
    ({"thought": "t", "judgment": "", "action": "get_study_status", "input": {"extra": 1}}, "인자"),
    ({"thought": "t", "judgment": "", "action": "final", "answer": ""}, "형식")])
def test_malformed_unknown_or_bad_argument_actions_are_recorded_and_not_executed(bad, expected):
    chat = Chat(bad, final("끝"))
    client = Client({})
    result = run_agent("q", client, chat)
    assert client.calls == [] and result["steps"][0]["status"] == "rejected" and expected in result["steps"][0]["observation"]
    assert expected in chat.prompts[1] and result["stopped"] == "final"


def test_fenced_json_reply_is_accepted():
    chat = Chat("```json\n" + json.dumps(final("짧은 답")) + "\n```")
    assert run_agent("q", Client({}), chat)["answer"] == "짧은 답"


def test_tool_failure_is_observed_once_and_shown_in_result():
    chat = Chat(step("get_study_status"), final("상태를 불러오지 못했습니다."))
    client = Client({("GET", "/api/study/status"): (503, {"error": {"message": "DB 오류"}})})
    result = run_agent("q", client, chat)
    assert len(client.calls) == 1 and "DB 오류" in chat.prompts[1]
    assert result["steps"][0]["status"] == "error" and result["errors"] == [{"tool": "get_study_status", "message": "DB 오류"}]


def test_llm_error_stops_and_is_reported():
    result = run_agent("q", Client({}), Chat(RuntimeError("모델 장애")))
    assert result["stopped"] == "llm_error" and result["errors"][0]["tool"] == "llm" and "모델 장애" not in result["answer"]


# --- LLM 호출 기록·일시 오류 재시도 ---

from google.genai import errors as genai_errors  # noqa: E402

from board.agent_api import classify_llm_error  # noqa: E402


def server_error(code=503, message="This model is currently experiencing high demand."):
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return cls(code, {"error": {"code": code, "message": message, "status": "UNAVAILABLE"}})


class Recorder:
    def __init__(self, fail=False):
        self.docs, self.fail = [], fail

    def __call__(self, doc):
        if self.fail:
            raise RuntimeError("Mongo 쓰기 실패")
        self.docs.append(doc)


class Clock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def run_logged(chat, client=None, recorder=None, clock=None, **kw):
    clock = clock or Clock()
    recorder = recorder if recorder is not None else Recorder()
    result = run_agent("비밀 질문 본문", client or Client({}), chat, log_call=recorder, sleep=clock.sleep,
                       clock=clock.time, model="gemini-test", **kw)
    return result, recorder, clock


@pytest.mark.parametrize("exc, kind, transient", [
    (server_error(503), "http_503", True), (server_error(500), "http_500", True), (server_error(429), "http_429", True),
    (server_error(400), "http_400", False), (server_error(403), "http_403", False), (TimeoutError("t"), "timeout", True),
    (ConnectionError("c"), "connection", True), (ValueError("v"), "other", False)])
def test_llm_errors_are_classified_and_only_temporary_ones_are_transient(exc, kind, transient):
    assert classify_llm_error(exc)[:2] == (kind, transient)


def test_503_then_success_is_retried_after_short_wait_and_each_attempt_is_logged_without_body():
    chat = Chat(server_error(503), final("짧은 답"))
    result, rec, clock = run_logged(chat)
    assert result["answer"] == "짧은 답" and result["stopped"] == "final" and clock.sleeps == [1]
    assert [(d["step"], d["attempt"], d["result"], d["error_type"]) for d in rec.docs] == [(1, 1, "error", "http_503"),
                                                                                         (1, 2, "ok", None)]
    first = rec.docs[0]
    assert first["run_id"] == result["run_id"] and first["model"] == "gemini-test" and first["http_status"] == 503
    assert first["error_class"] == "ServerError" and "high demand" in first["error_message"]
    assert isinstance(first["duration_ms"], int) and first["at"].tzinfo is not None
    assert set(first) == {"at", "run_id", "step", "attempt", "model", "result", "error_type", "http_status",
                          "error_class", "error_message", "duration_ms"}
    assert "비밀 질문 본문" not in repr(rec.docs) and "짧은 답" not in repr(rec.docs)


def test_retries_do_not_count_toward_llm_limit():
    chat = Chat(server_error(429), *[step("rag_brief", question=f"q{i}") for i in range(3)], final("끝"))
    result, rec, _ = run_logged(chat, Client({("POST", "/api/rag/brief"): BRIEF_OK}))
    assert result["stopped"] == "final" and len(chat.prompts) == 5 and rec.docs[0]["error_type"] == "http_429"


def test_exhausted_retries_stop_with_classified_message():
    chat = Chat(server_error(503), server_error(503), server_error(503), final("안 옴"))
    result, rec, clock = run_logged(chat)
    assert len(chat.prompts) == 3 and clock.sleeps == [1, 2] and result["stopped"] == "llm_error"
    assert "Gemini 서버 혼잡(503)" in result["errors"][0]["message"] and result["errors"][0]["tool"] == "llm"
    assert [d["attempt"] for d in rec.docs] == [1, 2, 3]


@pytest.mark.parametrize("exc", [server_error(400), server_error(403), ValueError("bad")])
def test_non_transient_errors_are_not_retried(exc):
    chat = Chat(exc, final("안 옴"))
    result, rec, clock = run_logged(chat)
    assert len(chat.prompts) == 1 and clock.sleeps == [] and result["stopped"] == "llm_error" and len(rec.docs) == 1


def test_retry_is_skipped_when_it_would_pass_the_run_deadline():
    clock = Clock()
    clock.now = 0

    class Slow(Chat):
        def generate(self, instruction, prompt):
            clock.now += 89  # 느린 실패: 1초 대기 후 재시도하면 실행 상한 90초에 닿는다
            return super().generate(instruction, prompt)

    result, rec, _ = run_logged(Slow(server_error(503), final("x")), clock=clock)
    assert result["stopped"] == "llm_error" and clock.sleeps == [] and len(rec.docs) == 1


def test_empty_and_invalid_json_are_logged_as_errors_but_not_retried():
    chat = Chat("", "not json", final("끝"))
    result, rec, clock = run_logged(chat)
    assert [d["error_type"] for d in rec.docs] == ["empty", "invalid_json", None] and clock.sleeps == []
    assert result["stopped"] == "final"


def test_log_write_failure_does_not_break_the_answer():
    result, _, _ = run_logged(Chat(server_error(503), final("짧은 답")), recorder=Recorder(fail=True))
    assert result["answer"] == "짧은 답" and result["stopped"] == "final"


def test_secret_like_text_is_removed_from_logged_error_message():
    exc = ValueError("bad key=AIzaSyA1234567890abcdefghijklmnopqrstu " + "x" * 500)
    result, rec, _ = run_logged(Chat(exc))
    msg = rec.docs[0]["error_message"]
    assert "AIza" not in msg and len(msg) <= 200


# --- HTTP ---

def make_app(tmp_path, chat):
    from board import create_app
    return create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True, "RAG_CHAT": chat,
                       "AGENT_LOG_PATH": str(tmp_path / "agent.jsonl")})


def test_api_takes_only_question_and_persists_redacted_log(tmp_path):
    app = make_app(tmp_path, Chat(final("짧은 답")))
    web = app.test_client()
    for body in ({"question": " "}, {"question": "a", "type": "order"}, {"question": "a", "notebook_id": A}):
        assert web.post("/api/agent/run", json=body).status_code == 400, body
    res = web.post("/api/agent/run", json={"question": "비밀 질문"})
    assert res.status_code == 200 and res.get_json()["answer"] == "짧은 답"
    saved = (tmp_path / "agent.jsonl").read_text()
    assert "비밀 질문" not in saved and json.loads(saved)["stopped"] == "final"
    assert json.loads(saved)["run_id"] == res.get_json()["run_id"]  # Mongo 실패(접속 불가)여도 응답은 성공


def test_api_without_llm_is_503(tmp_path):
    res = make_app(tmp_path, None).test_client().post("/api/agent/run", json={"question": "q"})
    assert res.status_code == 503 and "GEMINI_API_KEY" in res.get_json()["error"]["message"]


TEST_MONGO_URI = __import__("os").environ.get("TEST_MONGO_URI")


@pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")
def test_api_stores_llm_call_log_in_its_own_collection_without_body(tmp_path):
    import uuid
    from board import create_app
    db = f"agent_llm_log_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db, "TESTING": True, "RAG_CHAT_MODEL": "gemini-test",
                      "RAG_CHAT": Chat(server_error(503), final("짧은 답")), "AGENT_LOG_PATH": str(tmp_path / "a.jsonl"),
                      "AGENT_RETRY_DELAYS": (0, 0)})
    mongo = app.extensions["mongo_client"]
    try:
        res = app.test_client().post("/api/agent/run", json={"question": "비밀 질문"})
        assert res.status_code == 200
        docs = list(mongo[db]["agent_llm_calls"].find({}, {"_id": 0}).sort("attempt", 1))
        assert [(d["run_id"], d["attempt"], d["error_type"], d["model"]) for d in docs] == [
            (res.get_json()["run_id"], 1, "http_503", "gemini-test"), (res.get_json()["run_id"], 2, None, "gemini-test")]
        assert "비밀 질문" not in repr(docs) and "짧은 답" not in repr(docs)
        assert mongo[db].list_collection_names() == ["agent_llm_calls"]  # 다른 컬렉션에 쓰지 않는다
    finally:
        mongo.drop_database(db)
        mongo.close()


@pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")
def test_stats_script_counts_recent_attempts_by_error_type():
    import importlib.util
    import uuid
    from datetime import datetime, timedelta, timezone
    from pymongo import MongoClient
    spec = importlib.util.spec_from_file_location("agent_llm_stats", "scripts/agent_llm_stats.py")
    stats = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stats)
    mongo, db = MongoClient(TEST_MONGO_URI, tz_aware=True), f"agent_llm_stats_{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    doc = lambda result, kind, status, run, at=now: {"at": at, "run_id": run, "result": result, "error_type": kind,
                                                     "http_status": status, "duration_ms": 100}
    try:
        mongo[db]["agent_llm_calls"].insert_many([doc("error", "http_503", 503, "r1"), doc("error", "http_503", 503, "r2"),
                                                  doc("ok", None, None, "r1"), doc("error", "timeout", None, "r3", now - timedelta(days=2))])
        rows = stats.summarize(mongo[db]["agent_llm_calls"], now - timedelta(hours=24))
        assert [(r["result"], r["error_type"], r["count"], r["runs"]) for r in rows] == [("error", "http_503", 2, 2), ("ok", None, 1, 1)]
    finally:
        mongo.drop_database(db)
        mongo.close()
