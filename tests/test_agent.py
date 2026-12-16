"""Agent 테스트. Gemini는 FakeAgentLLM(정해 둔 응답), MCP는 진짜 서버 객체에 네트워크 없이 연결합니다.

시나리오마다 "Gemini가 이렇게 골랐다"를 정해 두고, 루프·안전장치·검증·로그가 맞게 동작하는지 봅니다.
API 호출 0번, 업비트 호출 0번 (가짜 시세).
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.genai import types

from agent import verify
from agent.history import ConversationStore
from agent.llm import FakeAgentLLM, GeminiAgentLLM, LLMStep, ToolCall, call
from agent.run_log import AgentRunLogger
from agent.service import AgentInputError, AgentRateLimited, AgentService
from app.market import MarketUnavailable
from mcp_server.server import Deps, build_server
from mcp_server.tool_log import ToolCallLogger
from mcp_server.tools.writing import SimilarSearch
from rag.llm import LLMError
from tests.test_mcp_tools import FakeCache, chroma_col, ticker  # noqa: F401  (chroma_col은 fixture)

BTC_PRICE = 140_250_000


def dup_draft() -> dict:
    """고정 글 1번과 같은 내용의 초안 (가짜 임베딩에서도 중복 후보가 나오도록)."""
    item = json.loads((Path(__file__).parent / "fixtures" / "posts.json").read_text(encoding="utf-8"))["posts"][0]
    return {"title": item["title"], "body": item["summary"]}


def final(**data) -> LLMStep:
    return LLMStep(text=json.dumps(data, ensure_ascii=False))


def fake_rag(question):
    return {"answer": "ETF 자금 유입이 5거래일 이어졌습니다 [1].", "insufficient_evidence": False,
            "sources": [{"number": 1, "post_id": 1, "title": "비트코인 현물 ETF, 5거래일 연속 순유입"}]}


@pytest.fixture
def mcp_server(app, tmp_path, chroma_col):  # noqa: F811
    emb, col = chroma_col
    deps = Deps(ticker_cache=FakeCache([ticker("BTC", BTC_PRICE), ticker("ETH", 5_000_000)]),
                similar_search=SimilarSearch(embedder=emb, open_col=lambda e: col))
    return build_server(deps, tool_logger=ToolCallLogger(str(tmp_path / "mcp_tools.jsonl")))


@pytest.fixture
def make_service(mcp_server, tmp_path):
    def make(*steps, rag=fake_rag, limit=0, server=None):
        llm = FakeAgentLLM(*steps)
        svc = AgentService(llm, rag, mcp_target=server or mcp_server,
                           run_logger=AgentRunLogger(str(tmp_path / "agent_runs.jsonl")), limit_per_min=limit)
        return svc, llm
    return make


def run_log(tmp_path):
    return [json.loads(x) for x in (tmp_path / "agent_runs.jsonl").read_text(encoding="utf-8").splitlines()]


# ---------- 정상 흐름 ----------

def test_price_question_uses_get_price(make_service, tmp_path):
    svc, llm = make_service(call("get_price", symbols=["BTC"]),
                            final(request_type="price", answer="BTC는 지금 140,250,000원입니다.", post_ids=[]))
    r = svc.run({"question": "BTC 지금 얼마야?"})
    assert r["status"] == "ok" and r["request_type"] == "price"
    assert r["used_tools"] == ["get_price"] and "140,250,000" in r["answer"]
    # Gemini에 넘긴 tool 목록: MCP 6개 + 로컬 2개 (chat은 전부)
    assert len(llm.calls[0]["tools"]) == 8 and "ask_board" in llm.calls[0]["tools"]
    # 두 번째 호출에는 tool 결과가 줄어든 채로 들어감 (필요한 필드만)
    tool_msg = llm.calls[1]["messages"][-1]
    sent = tool_msg["results"][0][1]["result"]
    assert set(sent["prices"][0]) == {"symbol", "name", "price", "change_pct", "high", "low"}
    log = run_log(tmp_path)[-1]
    assert log["status"] == "ok" and log["llm_calls"] == 2 and log["rounds"][0]["calls"][0]["tool"] == "get_price"


def test_parallel_calls_count_as_one_round(make_service):
    step = LLMStep(calls=[ToolCall("get_price", {"symbols": ["BTC"]}), ToolCall("get_sentiment_stats", {})])
    svc, llm = make_service(step, final(request_type="weekly_report", answer="이번 주 정리입니다.", post_ids=[]))
    r = svc.run({"question": "BTC 시세랑 이번 주 분위기"})
    assert r["status"] == "ok" and r["rounds"] == 1 and set(r["used_tools"]) == {"get_price", "get_sentiment_stats"}


def test_board_question_via_ask_board_shows_post_dates(make_service):
    svc, _ = make_service(call("ask_board", question="ETF 자금 유입 뉴스"),
                          final(request_type="board_qa", answer="ETF 자금이 5거래일 연속 들어왔습니다 [#1].", post_ids=[1, 999]))
    r = svc.run({"question": "ETF 자금 유입 관련 뉴스 알려줘"})
    assert r["status"] == "ok" and r["request_type"] == "board_qa"
    assert [p["id"] for p in r["posts"]] == [1]                    # 999는 tool 결과에 없던 ID라 버림
    assert r["posts"][0]["created_at"].startswith("2026-")         # RAG 출처에 작성일을 붙임


def test_comment_summary_type_comes_from_final_answer(make_service):
    svc, llm = make_service(call("get_post", post_id=3),
                            final(request_type="moderation", answer="격한 댓글은 없습니다 [#3].", post_ids=[3]))
    r = svc.run({"question": "이 글 댓글에 싸움 있어?", "post_id": 3})
    assert r["request_type"] == "moderation" and r["posts"][0]["id"] == 3
    assert "3번 게시글 화면" in llm.calls[0]["messages"][0]["text"]


def test_out_of_scope_ends_without_second_llm_call(make_service, tmp_path):
    svc, llm = make_service(call("reply_out_of_scope", kind="greeting"))
    r = svc.run({"question": "안녕?"})
    assert r["status"] == "ok" and r["request_type"] == "other" and r["reason"] == "out_of_scope"
    assert "안녕하세요" in r["answer"] and len(llm.calls) == 1


# ---------- 안전장치 ----------

def test_repeated_same_call_is_blocked(make_service, tmp_path):
    svc, llm = make_service(call("get_price", symbols=["BTC"]), call("get_price", symbols=["BTC"]))
    r = svc.run({"question": "BTC 얼마?"})
    assert r["status"] == "stopped" and r["reason"] == "repeated_call"
    assert run_log(tmp_path)[-1]["rounds"][1]["calls"][0]["status"] == "blocked"


def test_max_iterations(make_service):
    steps = [call("get_post", post_id=i) for i in range(1, 8)]
    svc, llm = make_service(*steps)
    r = svc.run({"question": "모든 글 다 봐줘"})
    assert r["status"] == "stopped" and r["reason"] == "max_iterations" and len(llm.calls) == 6


def test_recoverable_error_gets_one_retry(make_service, tmp_path):
    svc, llm = make_service(call("get_post", post_id=9999), call("get_post", post_id=3),
                            final(request_type="comment_summary", answer="댓글 요약입니다 [#3].", post_ids=[3]))
    r = svc.run({"question": "3번 글 댓글 요약"})
    assert r["status"] == "ok"
    err = llm.calls[1]["messages"][-1]["results"][0][1]
    assert err["error"] == "not_found"                             # 오류 이유를 Gemini에 돌려줌
    log = run_log(tmp_path)[-1]
    assert log["recovered"] is True and log["rounds"][0]["calls"][0]["error_code"] == "not_found"


def test_second_recoverable_error_stops(make_service):
    svc, llm = make_service(call("get_post", post_id=9999), call("get_post", post_id=8888))
    r = svc.run({"question": "글 요약"})
    assert r["status"] == "stopped" and r["reason"] == "tool_error"
    assert r["failure"]["error"] == "not_found" and "8888" in r["answer"]


def test_fatal_error_stops_immediately_with_reason(make_service, app, tmp_path, chroma_col):  # noqa: F811
    emb, col = chroma_col
    broken = build_server(Deps(ticker_cache=FakeCache(error=MarketUnavailable("timeout")),
                               similar_search=SimilarSearch(embedder=emb, open_col=lambda e: col)),
                          tool_logger=ToolCallLogger(str(tmp_path / "m2.jsonl")))
    svc, llm = make_service(call("get_price", symbols=["BTC"]), server=broken)
    r = svc.run({"question": "BTC 얼마?"})
    assert r["status"] == "stopped" and r["reason"] == "tool_error" and len(llm.calls) == 1
    assert "업비트" in r["answer"] and r["used_tools"] == ["get_price"]   # 실패 이유 + 사용한 tool


def test_rag_rate_limit_is_fatal(make_service):
    from rag.service import RateLimited

    def limited(q):
        raise RateLimited(30)
    svc, llm = make_service(call("ask_board", question="ETF"), rag=limited)
    r = svc.run({"question": "ETF 뉴스"})
    assert r["reason"] == "tool_error" and r["failure"]["error"] == "rate_limited" and len(llm.calls) == 1


def test_llm_429_returns_fixed_message(make_service):
    svc, _ = make_service(LLMError("quota", code=429))
    r = svc.run({"question": "BTC 얼마?"})
    assert r["status"] == "stopped" and r["reason"] == "rate_limited"


def test_invented_number_fails_verification(make_service):
    svc, _ = make_service(call("get_price", symbols=["BTC"]),
                          final(request_type="price", answer="BTC는 1억 5천만 원이고 내일 2억이 됩니다.", post_ids=[]))
    r = svc.run({"question": "BTC 얼마?"})
    assert r["status"] == "stopped" and r["reason"] == "verification_failed"
    assert "1.5e+08" in r["failure"]["message"] or "150000000" in r["failure"]["message"]


def test_answer_without_tool_fails_verification(make_service):
    svc, _ = make_service(final(request_type="board_qa", answer="그냥 답합니다.", post_ids=[]))
    r = svc.run({"question": "ETF 뉴스"})
    assert r["reason"] == "verification_failed" and r["failure"]["error"] == "missing_required_tool"


def test_disallowed_tool_in_check_draft(make_service):
    draft = {"title": "비트코인 ETF 자금 유입 계속", "body": "비트코인 현물 ETF에 며칠째 자금이 들어오고 있습니다."}
    svc, llm = make_service(call("ask_board", question="ETF"))
    svc.llm.steps.append(call("search_posts", query="ETF"))         # 두 번째도 허용 안 된 tool
    r = svc.run({"mode": "check_draft", "draft": draft})
    assert r["reason"] == "tool_error" and r["failure"]["error"] == "not_allowed"
    assert set(llm.calls[0]["tools"]) == {"detect_duplicate", "get_post", "suggest_tags", "get_price"}


# ---------- AI로 점검 (통합 시나리오) ----------

def test_check_draft_full_flow(make_service):
    draft = dup_draft()
    first = LLMStep(calls=[ToolCall("detect_duplicate", draft), ToolCall("suggest_tags", draft)])
    svc, llm = make_service(
        first, call("get_post", post_id=1),
        final(suggestion="comment", suggestion_reason="같은 내용의 글이 이미 있습니다.",
              improved_title="BTC 현물 ETF 순유입 지속, 가격 지지 가능할까", tags=["ETF", "BTC", "없는태그"],
              price_check="", answer="비슷한 글 [#1]이 있습니다.", post_ids=[1]))
    r = svc.run({"mode": "check_draft", "draft": draft})
    assert r["status"] == "ok" and r["request_type"] == "check_draft"
    c = r["check"]
    assert c["duplicate_level"] in ("high", "medium", "low") and c["related_posts"]
    assert c["suggestion"] == "comment" and c["improved_title"].startswith("BTC")
    assert "없는태그" not in c["tags"] and "BTC" in c["tags"]          # tool이 추천하지 않은 태그는 버림
    assert r["used_tools"] == ["detect_duplicate", "suggest_tags", "get_post"]


def test_check_draft_requires_get_post_when_candidates(make_service):
    draft = dup_draft()
    first = LLMStep(calls=[ToolCall("detect_duplicate", draft), ToolCall("suggest_tags", draft)])
    svc, _ = make_service(first, final(suggestion="new_post", improved_title="t", tags=[], answer="괜찮습니다.", post_ids=[]))
    r = svc.run({"mode": "check_draft", "draft": draft})
    assert r["reason"] == "verification_failed" and "get_post" in r["failure"]["message"]


# ---------- 입력 검사, 대화 기록, 제한 ----------

@pytest.mark.parametrize("payload", [
    {}, {"question": ""}, {"question": "x" * 501}, {"mode": "x", "question": "a"},
    {"mode": "check_draft"}, {"mode": "check_draft", "draft": {"title": "a", "body": "짧음"}},
    {"question": "a", "post_id": "3"},
])
def test_bad_input(payload):
    with pytest.raises(AgentInputError):
        AgentService.parse(payload)


def test_history_passed_to_next_question(make_service):
    svc, llm = make_service(call("get_price", symbols=["BTC"]),
                            final(request_type="price", answer="BTC는 140,250,000원입니다.", post_ids=[]),
                            call("get_price", symbols=["ETH"]),
                            final(request_type="price", answer="ETH는 5,000,000원입니다.", post_ids=[]))
    svc.run({"question": "BTC 얼마?", "session_id": "s1"})
    svc.run({"question": "그럼 이더리움은?", "session_id": "s1"})
    second_user = llm.calls[2]["messages"][0]["text"]
    assert "BTC 얼마?" in second_user and "140,250,000" in second_user


def test_history_store_limits():
    now = [0.0]
    store = ConversationStore(max_turns=2, ttl=60, clock=lambda: now[0])
    for i in range(3):
        store.add("s", f"q{i}", "a" * 900)
    turns = store.get("s")
    assert [q for q, _ in turns] == ["q1", "q2"] and len(turns[0][1]) == 500
    now[0] = 100
    assert store.get("s") == []                                    # 30분(여기선 60초) 지나면 지움


def test_rate_limit(make_service):
    svc, _ = make_service(call("reply_out_of_scope", kind="greeting"), limit=1)
    svc.run({"question": "안녕"})
    with pytest.raises(AgentRateLimited):
        svc.run({"question": "안녕"})


# ---------- API ----------

def test_api_agent_run(app, client, make_service):
    svc, _ = make_service(call("reply_out_of_scope", kind="unrelated"))
    app.extensions["agent_service"] = svc
    r = client.post("/api/agent/run", json={"question": "점심 뭐 먹지?"})
    assert r.status_code == 200 and r.get_json()["request_type"] == "other"
    assert client.post("/api/agent/run", json={}).status_code == 400


def test_api_agent_unavailable_when_mcp_down(app, client, tmp_path):
    svc = AgentService(FakeAgentLLM(), fake_rag, mcp_target="http://127.0.0.1:9/mcp",
                       run_logger=AgentRunLogger(str(tmp_path / "a.jsonl")), limit_per_min=0)
    app.extensions["agent_service"] = svc
    r = client.post("/api/agent/run", json={"question": "BTC 얼마?"})
    assert r.status_code == 503 and r.get_json()["error"] == "not_configured"


# ---------- 숫자 검증 ----------

@pytest.mark.parametrize("text, values", [
    ("BTC는 1억 4천만 원", [140_000_000]),
    ("140,250,000원, 2.5% 상승", [140_250_000, 2.5]),
    ("9500만 원 [#12]", [95_000_000]),
])
def test_extract_numbers(text, values):
    assert verify.extract_numbers(text) == values


def test_rounded_numbers_are_allowed():
    src = {"price": 140_250_000, "change_pct": 1.234}
    assert verify.unsupported_numbers("약 1억 4천만 원, 1.2% 상승", [src]) == []
    assert verify.unsupported_numbers("1억 6천만 원", [src]) == [160_000_000]
    assert verify.unsupported_numbers("3개 글이 있습니다", [src]) == []     # 10 이하 정수는 검사 안 함


# ---------- Gemini 변환 (실제 API 호출 없음) ----------

def test_gemini_step_disables_auto_calling_and_keeps_raw_content():
    sent = {}
    content = types.Content(role="model", parts=[
        types.Part(function_call=types.FunctionCall(name="get_price", args={"symbols": ["BTC"]}, id="c1"))])

    def generate_content(model, contents, config):
        sent.update(model=model, contents=contents, config=config)
        return SimpleNamespace(candidates=[SimpleNamespace(content=content)])

    llm = GeminiAgentLLM(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), model="m")
    from agent.tools import ASK_BOARD
    step = llm.step("sys", [{"role": "user", "text": "BTC?"}], [ASK_BOARD])
    assert step.calls == [ToolCall("get_price", {"symbols": ["BTC"]}, "c1")] and step.raw is content
    assert sent["config"].automatic_function_calling.disable is True
    assert sent["config"].tools[0].function_declarations[0].name == "ask_board"

    # 다음 요청: model 차례는 원본 그대로, tool 결과는 같은 id를 붙인 function_response
    llm.step("sys", [{"role": "user", "text": "BTC?"}, {"role": "model", "step": step},
                     {"role": "tool", "results": [(step.calls[0], {"result": {"price": 1}})]}], [ASK_BOARD])
    assert sent["contents"][1] is content
    fr = sent["contents"][2].parts[0].function_response
    assert fr.name == "get_price" and fr.id == "c1" and fr.response == {"result": {"price": 1}}


# ---------- 실행 스크립트 (agent/try_agent.py) ----------

def test_try_agent_runs_cases_with_post_id(make_service):
    from agent.try_agent import CASES, run_cases
    svc, llm = make_service(call("get_post", post_id=3),
                            final(request_type="comment_summary", answer="요약 [#3].", post_ids=[3]))
    out = run_cases(svc, [c for c in CASES if c["no"] == 4], pause=0, sleep=lambda s: None)
    assert out[0]["request"]["post_id"] and out[0]["result"]["status"] == "ok"
    assert sum(c["readme"] for c in CASES) == 5                  # README용 테스트 질문 5개


# ---------- 실제 Gemini 실행(2026-12-16)에서 발견한 문제의 회귀 테스트 ----------

def test_prompt_json_examples_use_single_braces():
    from agent.prompts import system_prompt
    for mode in ("chat", "check_draft"):
        assert "{{" not in system_prompt(mode, "2026-12-16")


def test_parse_final_accepts_doubled_braces():
    assert verify.parse_final('{{"answer": "a", "post_ids": [1]}}') == {"answer": "a", "post_ids": [1]}
    assert verify.parse_final("그냥 문장") is None


def test_negative_change_written_as_drop_is_allowed():
    src = {"prices": [{"change_pct": -0.3}, {"change_pct": -0.21}]}
    assert verify.unsupported_numbers("BTC는 0.3% 하락, ETH는 0.21% 하락", [src]) == []


def test_ask_board_citations_become_post_ids(make_service):
    svc, llm = make_service(call("ask_board", question="ETF"),
                            final(request_type="board_qa", answer="유입 [#1].", post_ids=[1]))
    svc.run({"question": "ETF 뉴스"})
    sent = llm.calls[1]["messages"][-1]["results"][0][1]["result"]
    assert "[#1]" in sent["answer"] and "[1]" not in sent["answer"]


def test_rejected_answer_is_logged(make_service, tmp_path):
    svc, _ = make_service(call("get_price", symbols=["BTC"]),
                          final(request_type="price", answer="BTC는 2억 원입니다.", post_ids=[]))
    svc.run({"question": "BTC 얼마?"})
    log = run_log(tmp_path)[-1]
    assert log["reason"] == "verification_failed" and "2억" in log["rejected_answer"]


def test_duplicate_candidates_get_dates(make_service):
    draft = dup_draft()
    svc, _ = make_service(call("detect_duplicate", **draft),
                          final(request_type="duplicate_check", answer="비슷한 글 [#1]이 있습니다.", post_ids=[1]))
    r = svc.run({"question": "이 글 올려도 돼? " + draft["title"]})
    assert r["posts"] and r["posts"][0]["created_at"]


def test_demo_comments_insert_once(app):
    from db.demo_comments import insert_demo_comments
    first = insert_demo_comments()
    assert first["inserted"] == 11 and len(first["posts"]) == 2
    assert insert_demo_comments()["inserted"] == 0                  # 두 번째 실행은 넣지 않음
