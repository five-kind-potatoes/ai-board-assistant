"""에이전트: 요청을 보고 어떤 일인지 분류하고, 필요한 tool을 골라 여러 번 부르며 답을 만들어요.

흐름
  요청 → 유형 분류(LLM 1번) → 감자밭 MCP 서버 띄우기 → tools/list에서 그 유형이 쓸 tool만 고르기
       → [LLM이 tool 고르기 → MCP tools/call → 결과를 LLM에게 돌려주기] 반복 → 최종 답변

- 반복 루프는 프레임워크 없이 OpenAI Responses API의 function calling으로 직접 돌려요.
  LLM이 tool 없이 글로 답하면 끝나요.
- 안전장치
  - 최대 MAX_STEPS번까지만 LLM에게 tool을 고르게 해요. 넘으면 tool 없이 지금까지 결과로 답을 마무리해요.
  - 같은 tool을 같은 입력으로 다시 부르면 실행하지 않고 "이미 불렀어요"를 돌려줘요.
    한 tool은 한 실행에 MAX_CALLS_PER_TOOL번까지예요.
  - tool이 실패하면 "[코드] 안내"를 그대로 LLM에게 주고, 최종 답변에 무엇을 못 했는지 적게 해요.
- tool은 MCP로 불러서 8단계의 검증, 오류 응답, tool_logs를 그대로 거쳐요.
  에이전트 실행 하나는 tool_logs에 kind="agent_run"으로 따로 남기고, 같은 run_id로 tool 호출 로그와 이어요.
- 할 일 tool(본인용)은 에이전트에게 주지 않아요. 서버도 POTATO_MEMBER 없이 띄워요.
"""
import asyncio
import json
import logging
import os
import re
import time
import uuid
from contextlib import AsyncExitStack
from datetime import date

from mcp import Client
from openai import OpenAIError

from repositories import tool_logs
from services import mcp_client, rag

log = logging.getLogger(__name__)

MAX_STEPS = 5            # LLM이 tool을 고르는 횟수 한도
MAX_CALLS_PER_TOOL = 3   # 한 실행에서 tool 하나를 부를 수 있는 횟수
NOT_FOUND = rag.NOT_FOUND

# 요청 유형. tools는 이 유형에서 LLM에게 보여 줄 MCP tool이에요 (나머지 유형은 9-2부터 더해요)
REQUEST_TYPES = {
    "question": {
        "label": "기록 질문",
        "when": "팀이 예전에 정하거나 이야기한 것을 묻는 요청 (회고 글, 댓글, 스프린트 팀 회고, 코어타임 기록)",
        "tools": ["search_records"],
        "guide": "search_records로 팀 기록을 찾아 답해. 결과가 질문과 맞지 않아 보이면 다른 말로 바꿔 한 번 더 찾아봐도 돼.",
    },
    "sprint": {
        "label": "스프린트 현황",
        "when": "이번 스프린트의 기간, 목표, 메모, 역할, 지난 스프린트에서 정한 Try를 묻는 요청",
        "tools": ["get_current_sprint", "search_records"],
        "guide": ("get_current_sprint로 이번 스프린트를 보고 답해. "
                  "Try를 실천했는지처럼 회고 기록이 더 필요할 때만 search_records로 찾아."),
    },
    "other": {
        "label": "그 밖",
        "when": "위 유형에 맞지 않는 요청 (내 할 일 보기나 체크, 글쓰기, 잡담, 특정 팀원을 평가해 달라는 요청 등)",
        "tools": [],
        "guide": ("tool 없이 짧게 답해. 지금 AI 매니저가 도울 수 있는 일(팀 기록 질문, 스프린트 현황)을 알려 줘. "
                  "할 일 보기나 체크는 각자 MCP 클라이언트(Claude Desktop 등)에 연결한 감자밭 할 일 tool로 하라고 안내해. "
                  "특정 팀원을 평가해 달라는 요청에는 평가하지 않는다고 말하고, 팀이 함께 이야기해 볼 질문을 하나 제안해."),
    },
}

CLASSIFY_INSTRUCTIONS = (
    "너는 '감자밭 협업 AI 매니저'의 요청 분류기야. 팀원의 요청을 아래 유형 중 하나로 나눠.\n\n"
    + "\n".join(f"- {name}: {t['when']}" for name, t in REQUEST_TYPES.items())
    + "\n\ntype과 reason(왜 그렇게 나눴는지 한국어 해요체 한 문장)을 JSON으로 답해."
)

CLASSIFY_FORMAT = {
    "type": "json_schema",
    "name": "request_type",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": list(REQUEST_TYPES)},
            "reason": {"type": "string"},
        },
        "required": ["type", "reason"],
        "additionalProperties": False,
    },
}

RUN_INSTRUCTIONS = """너는 '감자밭 협업 AI 매니저'야. 팀원의 요청을 tool로 확인한 사실만 가지고 처리해.
오늘 날짜: {today}
요청 유형: {label}. {guide}

규칙
1. tool 결과에 있는 내용만 말해. 결과로 답할 수 없으면 추측하지 말고 "{not_found}"라고 말해.
2. search_records 결과에는 ref 번호가 있어. 그 결과를 쓴 문장 끝에 [1]처럼 ref 번호를 붙여. 다른 tool 결과에는 번호를 붙이지 마.
3. tool이 실패하면("[코드] 안내") 같은 입력으로 다시 부르지 말고, 최종 답에 무엇을 왜 확인하지 못했는지(안내 문장을 짧게 옮겨서) 한 문장으로 적어.
4. 같은 주제의 결정이 여러 번 있으면 날짜를 비교해서 가장 최근 결정을 먼저 말해.
5. 특정 팀원을 평가하거나 서로 비교하지 마. 팀 단위의 사실과, 팀이 함께 이야기해 볼 질문으로 말해.
6. 한국어 해요체로 3~6문장 안으로 짧게 답해. 화면에 글자 그대로 보여서 마크다운(**, #, 표)은 쓰지 마."""

LIMIT_NOTE = f"tool을 고를 수 있는 횟수({MAX_STEPS}번)를 다 썼어요. 더 부르지 말고 지금까지 얻은 결과로 답을 마무리하세요."


class AgentError(Exception):
    """에이전트를 실행할 수 없을 때 (키가 없거나 채팅 API가 실패). 메시지는 화면에 그대로 보여 줘요."""


# ---------- LLM 호출 ----------

def _respond(**kwargs):
    client = rag._client()
    if client is None:
        raise AgentError("OpenAI 키가 없어서 AI 매니저를 쓸 수 없어요. .env의 OPENAI_API_KEY를 확인해 주세요.")
    model = os.getenv("OPENAI_CHAT_MODEL", "").strip()
    if not model:
        raise AgentError("채팅 모델이 없어요. .env의 OPENAI_CHAT_MODEL을 확인해 주세요.")
    try:
        return client.responses.create(model=model, timeout=60, **kwargs)
    except OpenAIError as e:
        log.warning("채팅 API가 실패했어요: %s", e)
        raise AgentError("AI 매니저가 답을 만들지 못했어요. 잠시 뒤에 다시 해 주세요.") from e


def classify(message):
    """요청 유형 분류. {"type", "reason"}"""
    res = _respond(instructions=CLASSIFY_INSTRUCTIONS, input=message, text={"format": CLASSIFY_FORMAT})
    data = mcp_client.parse_json(res.output_text) or {}
    if data.get("type") not in REQUEST_TYPES:
        log.warning("분류 결과를 읽지 못했어요: %s", res.output_text)
        return {"type": "other", "reason": "요청 유형을 알아내지 못했어요."}
    return {"type": data["type"], "reason": data.get("reason", "")}


# ---------- 한 번의 실행 ----------

class _Run:
    """실행 하나의 상태: 부른 tool, 실패, 근거를 모아요."""

    def __init__(self, run_id, rtype):
        self.run_id = run_id
        self.rtype = rtype
        self.allowed = REQUEST_TYPES[rtype]["tools"]
        self.client = None
        self.steps = []      # tool 호출 하나하나 (막힌 호출도)
        self.failures = []   # {"tool", "code", "message"}
        self.sources = []    # search_records 결과. number가 LLM에게 보여 준 ref 번호예요
        self.seen = set()    # (tool, 입력)
        self.hit_limit = False

    # --- tool 실행 ---

    async def execute(self, round_no, call):
        """LLM이 고른 tool 하나를 (막을 건 막고) 부르고, LLM에게 돌려줄 텍스트를 만들어요."""
        step = {"round": round_no, "tool": call.name, "arguments": None, "ok": False}
        self.steps.append(step)

        arguments = mcp_client.parse_json(call.arguments or "{}")
        if not isinstance(arguments, dict):
            step.update(blocked="입력이 JSON 객체가 아니에요")
            return "[INVALID_INPUT] 입력을 JSON 객체로 다시 만들어 주세요."
        step["arguments"] = arguments

        blocked = self._check(call.name, arguments)
        if blocked:
            step.update(blocked=blocked)
            return f"[BLOCKED] {blocked}"

        started = time.perf_counter()
        try:
            result = await self.client.call_tool(call.name, arguments)
            text = mcp_client.result_text(result)
            is_error = result.is_error
        except Exception:  # noqa: BLE001 - 서버와의 연결 문제도 tool 실패로 다뤄요
            log.exception("tool %s를 부르지 못했어요", call.name)
            text, is_error = "[INTERNAL] 감자밭 서버와 연결이 끊겼어요.", True
        step["duration_ms"] = round((time.perf_counter() - started) * 1000)

        if is_error:
            code, message = mcp_client.parse_failure(text)
            step.update(error_code=code, error_message=message)
            self.failures.append({"tool": call.name, "code": code, "message": message})
            return text

        step["ok"] = True
        if call.name == "search_records":
            text = self._number_sources(text)
        return text

    def _check(self, name, arguments):
        """막아야 하면 이유, 아니면 None."""
        if name not in self.allowed:
            return f"'{name}' tool은 이 요청에서 쓸 수 없어요."
        key = (name, json.dumps(arguments, sort_keys=True, ensure_ascii=False))
        if key in self.seen:
            return "같은 입력으로 이미 불렀어요. 앞의 결과를 보고 답하세요."
        if sum(1 for n, _ in self.seen if n == name) >= MAX_CALLS_PER_TOOL:
            return f"'{name}'은 한 번에 {MAX_CALLS_PER_TOOL}번까지 부를 수 있어요. 지금까지 결과로 답하세요."
        self.seen.add(key)
        return None

    def _number_sources(self, text):
        """search_records 결과마다 이 실행 전체에서 이어지는 ref 번호를 붙여요 (여러 번 검색해도 번호가 겹치지 않게)."""
        data = mcp_client.parse_json(text)
        if not isinstance(data, dict):
            return text
        for r in data.get("results", []):
            source = next((s for s in self.sources if s["url"] == r["url"] and s["text"] == r["text"]), None)
            if source is None:
                source = {"number": len(self.sources) + 1, "label": r["type"], "date": r["date"],
                          "url": r["url"], "text": r["text"], "score": r["score"]}
                self.sources.append(source)
            r.pop("rank", None)
            r["ref"] = source["number"]
        return json.dumps(data, ensure_ascii=False)

    # --- 반복 루프 ---

    async def loop(self, instructions, message, tools):
        """LLM이 tool을 고르면 부르고 결과를 돌려주기를 반복해요. 최종 답변 텍스트를 돌려줘요."""
        inputs = [{"role": "user", "content": message}]
        if self.failures:  # 서버에 못 붙었으면 LLM도 알게 해요
            inputs.append({"role": "developer", "content": "tool 서버에 연결하지 못했어요: "
                           + "; ".join(f["message"] for f in self.failures)})
        if not tools:
            return _respond(instructions=instructions, input=inputs).output_text.strip()

        for round_no in range(1, MAX_STEPS + 1):
            # 첫 번째는 tool을 꼭 하나 부르게 해요 (기록을 보지 않고 답하지 않게)
            res = _respond(instructions=instructions, input=inputs, tools=tools,
                           tool_choice="required" if round_no == 1 else "auto")
            calls = [item for item in res.output if item.type == "function_call"]
            if not calls:
                return res.output_text.strip()
            inputs += res.output
            for call in calls:
                output = await self.execute(round_no, call)
                inputs.append({"type": "function_call_output", "call_id": call.call_id, "output": output})

        self.hit_limit = True
        inputs.append({"role": "developer", "content": LIMIT_NOTE})
        return _respond(instructions=instructions, input=inputs, tools=tools, tool_choice="none").output_text.strip()

    # --- 결과 ---

    def tools_used(self):
        """실제로 실행한 tool (막힌 호출은 빼요). 이름, 부른 횟수, 실패 횟수."""
        used = {}
        for s in self.steps:
            if s.get("blocked"):
                continue
            entry = used.setdefault(s["tool"], {"name": s["tool"], "calls": 0, "failed": 0})
            entry["calls"] += 1
            entry["failed"] += 0 if s["ok"] else 1
        return list(used.values())

    def cited_sources(self, answer):
        numbers = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
        return [s for s in self.sources if s["number"] in numbers]


def _server_env(run_id, extra=None):
    """에이전트가 띄우는 감자밭 서버의 환경 변수.
    POTATO_MEMBER는 넘기지 않아요 (할 일 tool은 본인용). 근거 링크는 웹 화면에서 바로 열리게 상대 주소로 받아요."""
    return {"POTATO_CALLER": "agent", "POTATO_RUN_ID": run_id, "POTATO_BASE_URL": "", **(extra or {})}


async def run_async(message, server_env=None):
    """요청 하나를 처리해요. 노트북에서는 await run_async(...)로, Flask에서는 run(...)으로 불러요.
    server_env: 감자밭 서버에 더 넘길 환경 변수 (노트북에서 서버 쪽 키만 비워 실패를 확인할 때 써요).
    키가 없거나 채팅 API가 실패하면 AgentError."""
    run_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    log_entry = {"source": "agent", "kind": "agent_run", "run_id": run_id, "message": message}
    run = None
    try:
        kind = classify(message)
        rtype = REQUEST_TYPES[kind["type"]]
        run = _Run(run_id, kind["type"])
        log_entry.update(type=kind["type"], reason=kind["reason"])
        instructions = RUN_INSTRUCTIONS.format(today=date.today().isoformat(), label=rtype["label"],
                                               guide=rtype["guide"], not_found=NOT_FOUND)

        async with AsyncExitStack() as stack:
            tools = []
            if run.allowed:
                try:
                    run.client = await stack.enter_async_context(
                        Client(mcp_client.potato_server(_server_env(run_id, server_env))))
                    listed = await run.client.list_tools()
                    tools = [mcp_client.to_openai_tool(t) for t in listed.tools if t.name in run.allowed]
                except Exception:  # noqa: BLE001 - 서버에 못 붙어도 실패 이유를 담아 답해요
                    log.exception("감자밭 MCP 서버에 붙지 못했어요")
                    run.failures.append({"tool": "감자밭 MCP 서버", "code": "UNAVAILABLE",
                                         "message": "감자밭 tool 서버를 켜지 못했어요."})
            answer = await run.loop(instructions, message, tools)

        result = {
            "run_id": run_id,
            "type": kind["type"],
            "type_label": rtype["label"],
            "reason": kind["reason"],
            "answer": answer,
            "tools_used": run.tools_used(),
            "failures": run.failures,
            "sources": run.cited_sources(answer),
            "steps": run.steps,
            "hit_limit": run.hit_limit,
        }
        log_entry.update(ok=True, answer=answer[:300])
        return result
    except AgentError as e:
        log_entry.update(ok=False, error_message=str(e))
        raise
    finally:
        if run is not None:
            log_entry.update(steps=run.steps, tools_used=run.tools_used(), failures=run.failures,
                             hit_limit=run.hit_limit)
        log_entry["duration_ms"] = round((time.perf_counter() - started) * 1000)
        _write_log(log_entry)


def run(message, server_env=None):
    return asyncio.run(run_async(message, server_env))


def _write_log(entry):
    """로그를 못 남겨도 답은 그대로 돌려줘요."""
    try:
        tool_logs.add(entry)
    except Exception:  # noqa: BLE001
        log.exception("tool_logs에 에이전트 실행을 남기지 못했어요")
