"""Agent 2단계 (1/4): Gemini의 tool calling을 "한 걸음"씩 부르는 창구.

결정 1(수동 function calling): Gemini는 "어떤 tool을 어떤 인자로 부를지"만 정해서 돌려주고,
실제 실행과 반복은 runner.py가 합니다. 그래서 SDK의 자동 함수 호출(AFC)을 끕니다.

대화 기록(messages)은 우리 형식으로 들고 있습니다. Gemini 형식으로는 부를 때만 바꿉니다.
    {"role": "user",  "text": "..."}
    {"role": "model", "step": LLMStep}                  # Gemini 응답 원본(raw)을 그대로 보관
    {"role": "tool",  "results": [(ToolCall, dict)]}     # 이번 라운드 tool 결과들
model 차례를 원본 그대로 다시 보내는 이유: Gemini 3는 응답에 "생각 서명(thought signature)"을 붙이고,
다음 요청에 그 서명이 그대로 있어야 이어서 추론합니다. 우리가 다시 조립하면 서명이 빠질 수 있습니다.

- GeminiAgentLLM: 실제 Gemini 호출
- FakeAgentLLM:   정해 둔 응답을 차례로 돌려주는 가짜 (테스트용, API 호출 0)
"""
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from rag.embedding import call_with_retry
from rag.llm import DEFAULT_LLM_MODEL, LLMError


@dataclass
class ToolCall:
    name: str
    args: dict
    id: str | None = None            # Gemini 3는 호출마다 id를 줌. 결과를 돌려줄 때 같은 id를 붙임


@dataclass
class LLMStep:
    """Gemini 한 번의 응답. calls가 비어 있으면 "최종 답변(text)"입니다."""
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None                  # Gemini의 Content 원본 (다음 요청에 그대로 넣음)


class AgentLLM:
    model_id: str

    def step(self, system: str, messages: list[dict], tools: list) -> LLMStep:
        raise NotImplementedError


class GeminiAgentLLM(AgentLLM):
    RETRYABLE_HTTP = {429, 500, 502, 503, 504}

    def __init__(self, api_key: str | None = None, model: str | None = None, client=None,
                 max_retries: int = 1, timeout_sec: float = 30.0, sleep: Callable[[float], None] = time.sleep):
        # 재시도 1번만: Agent는 한 질문에 여러 번 부르므로, 429에 오래 매달리면 무료 한도와 응답 시간을 둘 다 씀
        self.model_id = (model or os.getenv("AGENT_LLM_MODEL") or os.getenv("LLM_MODEL") or DEFAULT_LLM_MODEL
                         ).strip().removeprefix("models/")
        self.max_retries, self._sleep = max_retries, sleep
        self._api_key = (api_key or os.getenv("GOOGLE_API_KEY") or "").strip()
        if client is None:
            if not self._api_key:
                raise LLMError("GOOGLE_API_KEY가 설정되지 않았습니다. .env 파일에 키를 넣어 주세요.")
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=self._api_key,
                                  http_options=types.HttpOptions(timeout=int(timeout_sec * 1000)))
        self._client = client

    # ---- 우리 형식 → Gemini 형식 ----
    @staticmethod
    def _contents(messages: list[dict]):
        from google.genai import types
        out = []
        for m in messages:
            if m["role"] == "user":
                out.append(types.Content(role="user", parts=[types.Part(text=m["text"])]))
            elif m["role"] == "model":
                out.append(m["step"].raw)                       # 원본 그대로 (생각 서명 보존)
            else:                                               # tool 결과는 user 차례의 function_response 부품
                out.append(types.Content(role="user", parts=[
                    types.Part.from_function_response(name=c.name, response=resp, id=c.id)
                    for c, resp in m["results"]
                ]))
        return out

    def step(self, system: str, messages: list[dict], tools: list) -> LLMStep:
        return call_with_retry(lambda: self._call(system, messages, tools),
                               max_retries=self.max_retries, sleep=self._sleep)

    def _call(self, system, messages, tools) -> LLMStep:
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.input_schema)
                for t in tools
            ])],
            # 핵심: 자동 함수 호출을 끔. SDK가 함수를 대신 실행하지 않고 function_call을 그대로 돌려줌
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            # AUTO: tool을 부를지, 바로 답할지 Gemini가 정함
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="AUTO")),
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            max_output_tokens=2048,
            # temperature는 지정하지 않음: Gemini 3 문서가 기본값(1.0) 유지를 권장 (낮추면 반복·루프가 생길 수 있다고 함)
        )
        try:
            res = self._client.models.generate_content(model=self.model_id, contents=self._contents(messages),
                                                       config=config)
        except errors.APIError as e:
            code = getattr(e, "code", None)
            raise LLMError(self._redact(f"Gemini API 오류 {code}: {e}"),
                           retryable=code in self.RETRYABLE_HTTP, code=code) from None
        except Exception as e:
            name = type(e).__name__
            transient = any(k in name for k in ("Timeout", "Connect", "Network", "Transport"))
            raise LLMError(self._redact(f"{name}: {e}"), retryable=transient) from None

        if not res.candidates or res.candidates[0].content is None:
            raise LLMError("LLM이 빈 응답을 돌려줬습니다.")
        content = res.candidates[0].content
        parts = content.parts or []
        calls = [ToolCall(p.function_call.name, dict(p.function_call.args or {}), p.function_call.id)
                 for p in parts if p.function_call]
        text = "".join(p.text for p in parts if p.text and not p.thought)   # 생각(thought) 부분은 답변이 아님
        if not calls and not text.strip():
            raise LLMError("LLM이 빈 응답을 돌려줬습니다.")
        return LLMStep(text=text, calls=calls, raw=content)

    def _redact(self, message: str) -> str:
        return message.replace(self._api_key, "***") if self._api_key else message


class FakeAgentLLM(AgentLLM):
    """정해 둔 LLMStep(또는 예외)을 차례로 돌려줍니다. 받은 messages·tools를 기록해 테스트가 확인합니다."""

    def __init__(self, *steps, model_id: str = "fake-agent-llm"):
        self.model_id = model_id
        self.steps = list(steps)
        self.calls: list[dict] = []

    def step(self, system, messages, tools) -> LLMStep:
        self.calls.append({"system": system, "messages": list(messages), "tools": [t.name for t in tools]})
        s = self.steps.pop(0) if self.steps else LLMStep(text="(가짜 LLM 응답 없음)")
        if isinstance(s, Exception):
            raise s
        return s


def call(name: str, **args) -> LLMStep:
    """테스트 편의: tool 호출 1개짜리 LLMStep."""
    return LLMStep(calls=[ToolCall(name, args)])
