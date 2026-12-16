"""Agent 2단계 (4/4): 루프와 안전장치. 이 파일이 Agent의 심장입니다.

    질문 → [Gemini] tool 고르기 → [여기] 검사 → tool 실행 → 결과를 Gemini에 → … → 최종 답변 → [여기] 검증

판단(어떤 tool을 어떤 인자로)은 Gemini가 하고, 이 파일은 "감시와 기록"만 합니다 (결정 1).

안전장치 (과제 9. 필수 항목)
- 최대 반복: Gemini 호출 최대 MAX_ROUNDS번. 한 라운드에 tool 여러 개를 동시에 불러도 1라운드 (결정 5)
- 같은 tool + 같은 인자 반복 금지: 두 번째 호출은 실행하지 않고 즉시 멈춤 (reason=repeated_call)
- 허용되지 않은 tool: 실행하지 않고 not_allowed 오류로 돌려줌 (결정 3)
- tool 실패 (결정 4)
    복구 가능(invalid_input, not_found, not_allowed): 이유를 Gemini에 돌려주고 1번만 다시 기회를 줌
    치명적(upstream_unavailable, internal, rate_limited): 즉시 멈추고 고정 문장 + 실패 이유
- 최종 답변 검증 (결정 6): 근거 없는 숫자, 빠진 필수 tool → 고정 문장으로 멈춤 (재시도 없음)
- 사용한 tool 목록과 실행 로그 (결정 7)
"""
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime

import anyio

from agent import verify
from agent.llm import AgentLLM, ToolCall
from agent.prompts import REQUEST_TYPES, system_prompt, user_message
from agent.run_log import AgentRunLogger
from agent.tools import OUT_OF_SCOPE, ToolOutcome, Toolbox, allowed_specs, trim_result
from mcp_server.tool_log import KST
from rag.llm import LLMError

MAX_ROUNDS = 6

# 멈출 때 사용자에게 보여 줄 고정 문장. LLM이 쓰지 않으므로 항상 같은 문장이 나갑니다.
STOP_MESSAGES = {
    "max_iterations": "여러 번 시도했지만 답을 정리하지 못했습니다. 질문을 조금 더 구체적으로 다시 해 주세요.",
    "repeated_call": "같은 조회를 반복하려 해서 중단했습니다. 질문을 조금 바꿔 다시 시도해 주세요.",
    "tool_error": "필요한 정보를 가져오지 못해 답하지 못했습니다.",
    "verification_failed": "답변을 확인하는 과정에서 근거가 부족한 내용이 발견되어 답을 보여 드리지 않습니다. 다시 시도해 주세요.",
    "llm_error": "AI 서비스 호출에 실패했습니다. 잠시 후 다시 시도해 주세요.",
    "rate_limited": "AI 서비스 이용 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.",
}
OUT_OF_SCOPE_MESSAGES = {
    "greeting": "안녕하세요! 코인 뉴스 게시판 도우미입니다. 뉴스 내용, 시세, 호재/악재 통계, 글쓰기 점검을 도와드릴 수 있어요.",
    "unrelated": "저는 이 게시판의 뉴스·시세·글쓰기만 도와드릴 수 있어요. 게시판과 관련된 질문을 해 주세요.",
    "investment_advice": "매수·매도 추천이나 가격 예측은 드릴 수 없어요. 관련 뉴스와 현재 시세는 찾아 드릴 수 있습니다.",
}

# 첫 라운드에 고른 tool → 요청 유형 (최종 답변에 유형이 없거나 틀렸을 때 쓰는 대체값)
TOOL_TYPE = {
    "ask_board": "board_qa", "search_posts": "board_qa", "detect_duplicate": "duplicate_check",
    "suggest_tags": "writing_help", "get_post": "comment_summary", "get_sentiment_stats": "weekly_report",
    "get_price": "price", OUT_OF_SCOPE: "other",
}


@dataclass
class AgentRequest:
    question: str
    mode: str = "chat"                        # chat | check_draft
    post_id: int | None = None                # 상세 화면에서 연 챗봇이면 그 글 ID
    draft: dict | None = None                 # check_draft: {"title", "body"}
    history: list[tuple[str, str]] = field(default_factory=list)


def _key(call: ToolCall) -> str:
    """같은 호출인지 비교하는 열쇠. 인자 순서가 달라도 같게 보이도록 키를 정렬합니다."""
    return call.name + json.dumps(call.args, sort_keys=True, ensure_ascii=False)


def _unique(names: list[str]) -> list[str]:
    return list(dict.fromkeys(names))


class Run:
    """실행 1번의 상태. 끝나면 result()로 API 응답을, log_record()로 로그 1줄을 만듭니다."""

    def __init__(self, req: AgentRequest):
        self.req = req
        self.run_id = uuid.uuid4().hex[:12]
        self.started = time.perf_counter()
        self.rounds: list[dict] = []
        self.called: list[str] = []                       # 실제로 실행한 tool (순서대로, 중복 포함)
        self.outcomes: dict[str, list] = {}               # tool 이름 → 성공 결과들(줄인 것)
        self.llm_calls = 0
        self.recovered = False
        self.failure: dict | None = None                  # 멈추게 한 tool 오류
        self.status, self.reason = "ok", None
        self.request_type: str | None = None
        self.answer = ""
        self.post_ids: list[int] = []
        self.check: dict | None = None
        self.rejected_answer: str | None = None          # 검증에서 막힌 답변 원문 (로그에만, 화면에는 안 보임)

    def stop(self, reason: str, failure: dict | None = None, answer: str | None = None):
        self.status, self.reason = "stopped", reason
        self.failure = failure
        msg = answer or STOP_MESSAGES[reason]
        if failure and reason == "tool_error":
            # 과제: "tool 실패 시 실패 이유를 최종 답변에 반영". 이유는 우리 서버가 만든 문장이라 그대로 보여도 됨
            msg += f" ({failure['tool']} 실패: {failure['message']})"
        self.answer = msg

    # ---- 결과에 나온 글 목록 (제목·작성일). 답변이 인용한 글 ID를 화면에 보여 줄 때 씀 ----
    def known_posts(self) -> dict[int, dict]:
        posts: dict[int, dict] = {}

        def add(pid, title, created_at=None):
            if isinstance(pid, int):
                cur = posts.setdefault(pid, {"id": pid, "title": title, "created_at": created_at, "url": f"/posts/{pid}"})
                cur["created_at"] = cur["created_at"] or created_at

        for data in self.outcomes.get("search_posts", []):
            for p in data.get("posts", []):
                add(p.get("id"), p.get("title"), p.get("created_at"))
        for p in self.outcomes.get("get_post", []):
            add(p.get("id"), p.get("title"), p.get("created_at"))
        for data in self.outcomes.get("ask_board", []):
            for s in data.get("sources", []):
                add(s.get("post_id"), s.get("title"), s.get("created_at"))
        for data in self.outcomes.get("detect_duplicate", []):
            for c in data.get("candidates", []):
                add(c.get("post_id"), c.get("title"))
        return posts

    def result(self) -> dict:
        known = self.known_posts()
        ids = [i for i in self.post_ids if i in known]          # 결과에 없던 글 ID(지어낸 ID)는 버림
        return {
            "run_id": self.run_id,
            "status": self.status,
            "reason": self.reason,
            "request_type": self.request_type,
            "request_type_label": REQUEST_TYPES.get(self.request_type or "", None),
            "answer": self.answer,
            "posts": [known[i] for i in _unique(ids)],
            "check": self.check,
            "used_tools": _unique(self.called),                  # 과제: "최종 답변에 사용한 tool 목록 표시"
            "failure": self.failure,
            "rounds": len(self.rounds),
            "duration_ms": int((time.perf_counter() - self.started) * 1000),
        }

    def log_record(self, model_id: str) -> dict:
        r = self.result()
        return {
            "run_id": self.run_id, "mode": self.req.mode, "question": self.req.question, "post_id": self.req.post_id,
            "request_type": self.request_type, "status": self.status, "reason": self.reason,
            "recovered": self.recovered, "failure": self.failure, "rounds": self.rounds,
            "used_tools": r["used_tools"], "llm_calls": self.llm_calls, "model": model_id,
            "answer": self.answer, "rejected_answer": self.rejected_answer, "duration_ms": r["duration_ms"],
        }


async def run_agent(req: AgentRequest, llm: AgentLLM, toolbox: Toolbox, run_logger: AgentRunLogger | None = None,
                    max_rounds: int = MAX_ROUNDS, today: str | None = None) -> dict:
    run = Run(req)
    try:
        await _loop(run, req, llm, toolbox, max_rounds, today or datetime.now(KST).date().isoformat())
    finally:
        if run_logger:
            run_logger.write(run.log_record(llm.model_id))       # 실패해도 로그는 반드시 남김
    return run.result()


async def _loop(run: Run, req: AgentRequest, llm: AgentLLM, toolbox: Toolbox, max_rounds: int, today: str):
    tools = allowed_specs(toolbox.specs, req.mode)
    allowed = {t.name for t in tools}
    system = system_prompt(req.mode, today)
    messages: list[dict] = [{"role": "user", "text": user_message(req.question, req.history, req.post_id, req.draft)}]
    seen: set[str] = set()
    error_budget = 1                                   # 복구 가능한 오류를 Gemini에 돌려주는 기회 (결정 4)

    for round_no in range(1, max_rounds + 1):
        # ① Gemini에게 다음 행동을 물음 (동기 함수라 스레드에서 실행: MCP 연결의 비동기 작업을 막지 않도록)
        t0 = time.perf_counter()
        try:
            step = await anyio.to_thread.run_sync(llm.step, system, messages, tools)
        except LLMError as e:
            run.stop("rate_limited" if e.code == 429 else "llm_error")
            return
        finally:
            run.llm_calls += 1
        llm_ms = int((time.perf_counter() - t0) * 1000)

        # ② tool 호출이 없으면 최종 답변 → 검증 후 끝
        if not step.calls:
            _finish(run, req, step.text, today)
            return

        record = {"round": round_no, "llm_ms": llm_ms, "calls": []}
        run.rounds.append(record)
        if run.request_type is None:                   # 첫 라운드의 tool 선택 = 요청 유형 분류 (결정 2)
            run.request_type = "check_draft" if req.mode == "check_draft" else TOOL_TYPE.get(step.calls[0].name, "other")
        messages.append({"role": "model", "step": step})

        # ③ 이번 라운드의 tool들을 검사하고 실행
        results, round_errors = [], []
        for call in step.calls:
            entry = {"tool": call.name, "args": call.args}
            record["calls"].append(entry)

            if call.name == OUT_OF_SCOPE and OUT_OF_SCOPE in allowed:
                # 범위 밖 질문: Gemini를 다시 부르지 않고 고정 문장으로 끝 (질문당 Gemini 1번)
                entry["status"] = "ok"
                run.called.append(call.name)
                run.request_type = "other"
                kind = call.args.get("kind")
                run.answer = OUT_OF_SCOPE_MESSAGES.get(kind, OUT_OF_SCOPE_MESSAGES["unrelated"])
                run.reason = "out_of_scope"
                return

            key = _key(call)
            if key in seen:                            # 같은 tool + 같은 인자 → 실행하지 않고 중단
                entry["status"] = "blocked"
                run.stop("repeated_call")
                return
            seen.add(key)

            if call.name not in allowed:
                outcome = ToolOutcome(False, error="not_allowed",
                                      message=f"이 화면에서는 {call.name}을(를) 쓸 수 없습니다. 쓸 수 있는 tool: {', '.join(sorted(allowed))}")
            else:
                t1 = time.perf_counter()
                outcome = await toolbox.call(call.name, call.args)
                outcome.duration_ms = int((time.perf_counter() - t1) * 1000)
                run.called.append(call.name)
            entry.update(status="ok" if outcome.ok else "error", duration_ms=outcome.duration_ms)

            if outcome.ok:
                trimmed = trim_result(call.name, outcome.data)
                run.outcomes.setdefault(call.name, []).append(trimmed)
                results.append((call, {"result": trimmed}))
                continue

            entry.update(error_code=outcome.error, error_message=outcome.message)
            failure = {"tool": call.name, "error": outcome.error, "message": outcome.message}
            if outcome.fatal:                          # 치명적 오류 → 즉시 중단 (Gemini 재호출 없음)
                run.stop("tool_error", failure)
                return
            round_errors.append(failure)
            results.append((call, {"error": outcome.error, "message": outcome.message}))

        # ④ 복구 가능한 오류: 기회는 1번. 두 번째로 오류가 난 라운드면 중단
        if round_errors:
            if error_budget == 0:
                run.stop("tool_error", round_errors[-1])
                return
            error_budget -= 1
            record["recovery"] = True
        elif error_budget == 0 and not run.recovered:
            run.recovered = True                       # 오류 뒤에 다시 성공 → "복구됨"으로 로그에 남김

        messages.append({"role": "tool", "results": results})

    run.stop("max_iterations")                         # MAX_ROUNDS번 모두 tool만 부르고 답을 못 냄


def _finish(run: Run, req: AgentRequest, text: str, today: str):
    """최종 답변을 꺼내고 검증합니다 (결정 6)."""
    data = verify.parse_final(text) or {}
    answer = data.get("answer") if isinstance(data.get("answer"), str) else text.strip()
    rtype = data.get("request_type")
    if req.mode == "check_draft":
        run.request_type = "check_draft"
    elif rtype in REQUEST_TYPES and rtype != "check_draft":
        run.request_type = rtype                       # Gemini가 적은 유형 (댓글 요약 vs 운영자 보조 구분)
    run.post_ids = [i for i in data.get("post_ids", []) if isinstance(i, int)] if isinstance(data.get("post_ids"), list) else []

    if req.mode == "check_draft":
        run.check = _build_check(run, data)

    # ① 필수 tool
    missing = verify.missing_required(req.mode, run.called, run.outcomes)
    if missing:
        run.stop("verification_failed")
        run.failure = {"tool": None, "error": "missing_required_tool", "message": f"필요한 tool을 부르지 않음: {', '.join(missing)}"}
        return
    # ② 근거 없는 숫자: 답변과 점검 결과의 모든 문장을, 이번 실행의 tool 결과 + 사용자 입력과 비교
    checked_text = " ".join([answer] + [str(v) for k, v in (run.check or {}).items()
                                        if k in ("suggestion_reason", "improved_title", "price_check")])
    sources = [run.outcomes, req.question, req.draft or {}, req.history, today, req.post_id or 0]
    bad = verify.unsupported_numbers(checked_text, sources)
    if bad:
        run.rejected_answer = checked_text                 # 왜 막혔는지 나중에 로그에서 확인할 수 있게
        run.stop("verification_failed")
        run.failure = {"tool": None, "error": "unsupported_number",
                       "message": "tool 결과에 없는 숫자: " + ", ".join(f"{b:g}" for b in bad[:5])}
        run.check = None
        return
    run.answer = answer


def _build_check(run: Run, data: dict) -> dict:
    """"AI로 점검" 결과. 중복 판단·관련 글·태그 후보는 tool 결과에서 코드가 직접 가져오고(믿을 수 있음),
    LLM에게서는 문장(제목 개선, 제안 이유)만 받습니다."""
    dup = (run.outcomes.get("detect_duplicate") or [{}])[0]
    tags_out = (run.outcomes.get("suggest_tags") or [{}])[0]
    tool_tags = [t["tag"] for t in tags_out.get("tags", [])] + list(tags_out.get("coins", []))
    llm_tags = [t for t in data.get("tags", []) if isinstance(t, str)] if isinstance(data.get("tags"), list) else []
    # LLM이 고른 태그 중 tool이 추천한 것만 인정. 하나도 없으면 tool 추천을 그대로 씀
    tags = [t for t in llm_tags if t in tool_tags] or tool_tags
    level = dup.get("duplicate_level")
    suggestion = data.get("suggestion")
    if suggestion not in ("new_post", "comment"):
        suggestion = "comment" if level == "high" else "new_post"
    title = data.get("improved_title")
    return {
        "duplicate_level": level,
        "recommendation": dup.get("recommendation"),
        "related_posts": dup.get("candidates", []),
        "suggestion": suggestion,
        "suggestion_reason": data.get("suggestion_reason") if isinstance(data.get("suggestion_reason"), str) else "",
        "improved_title": title[:100] if isinstance(title, str) and title.strip() else None,
        "tags": _unique(tags)[:5],
        "price_check": data.get("price_check") if isinstance(data.get("price_check"), str) else "",
    }
