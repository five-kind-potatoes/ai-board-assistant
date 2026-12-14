"""RAG 5단계 (1/4): 답변을 만드는 LLM 호출.

임베딩(embedding.py)과 같은 구조입니다. 호출 방법이 두 가지이고 같은 모양(LLM)이라서,
ask.py는 어느 쪽이 들어왔는지 신경 쓰지 않습니다.

- GeminiLLM: 실제 Gemini 호출
- FakeLLM:   정해 둔 응답을 돌려주는 가짜. 테스트용 (API 호출 0)

LLM은 "답변 JSON 문자열"만 돌려줍니다. 그 JSON을 검사하고 인용을 확인하는 일은 ask.py가 합니다.
LLM 출력은 믿지 않고 코드가 검증한다는 원칙입니다.
"""
import os
import time
from typing import Callable

from rag.embedding import UpstreamError, call_with_retry

DEFAULT_LLM_MODEL = "gemini-3.5-flash-lite"

# LLM이 반드시 지켜야 하는 출력 모양 (Gemini의 "구조화 출력"). 모양이 정해져 있으면 코드가 검사하기 쉽습니다.
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},                                   # 한국어 답변. 문장마다 [1] 같은 근거 번호
        "used_sources": {"type": "array", "items": {"type": "integer"}},  # 실제로 쓴 근거 번호
        "enough_evidence": {"type": "boolean"},                         # 근거만으로 답할 수 있었는가
    },
    "required": ["answer", "used_sources", "enough_evidence"],
}


class LLMError(UpstreamError):
    """LLM 호출 실패 또는 응답 형식 불량."""


class LLM:
    model_id: str

    def generate(self, system: str, user: str) -> str:
        """시스템 규칙 + 사용자 메시지 → 답변 JSON 문자열."""
        raise NotImplementedError


class GeminiLLM(LLM):
    """Gemini 호출. 웹 요청 안에서 쓰므로 오래 기다리지 않습니다 (재시도 2번, 30초 제한)."""

    RETRYABLE_HTTP = {429, 500, 502, 503, 504}

    def __init__(self, api_key: str | None = None, model: str | None = None, client=None,
                 max_retries: int = 2, timeout_sec: float = 30.0,
                 sleep: Callable[[float], None] = time.sleep,
                 schema: dict | None = None, max_output_tokens: int = 1024):
        # schema: 강제할 출력 JSON 모양. 기본은 RAG 답변 모양(ANSWER_SCHEMA).
        #         감성 분류(sentiment/)처럼 다른 일에 같은 클래스를 쓸 때는 그 일의 스키마를 넘깁니다.
        self.schema = schema or ANSWER_SCHEMA
        self.max_output_tokens = max_output_tokens
        self.model_id = (model or os.getenv("LLM_MODEL") or DEFAULT_LLM_MODEL).strip().removeprefix("models/")
        self.max_retries = max_retries
        self._sleep = sleep
        self._api_key = (api_key or os.getenv("GOOGLE_API_KEY") or "").strip()   # 공백 방어
        if client is None:
            if not self._api_key:
                raise LLMError("GOOGLE_API_KEY가 설정되지 않았습니다. .env 파일에 키를 넣어 주세요.")
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self._api_key,
                                  http_options=types.HttpOptions(timeout=int(timeout_sec * 1000)))
        self._client = client

    def generate(self, system: str, user: str) -> str:
        return call_with_retry(lambda: self._call_api(system, user), max_retries=self.max_retries,
                               sleep=self._sleep)

    def _call_api(self, system: str, user: str) -> str:
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            system_instruction=system,        # 규칙은 시스템 영역에 둠. 사용자 메시지(근거·질문)와 분리
            temperature=0,                    # 같은 입력에는 같은 답 (재현성)
            max_output_tokens=self.max_output_tokens,
            response_mime_type="application/json",
            response_json_schema=self.schema,
            # 근거를 읽고 짧게 답하는 일이라 긴 "생각"이 필요 없습니다 (생각 토큰은 출력 한도와 시간을 씀)
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        )
        try:
            res = self._client.models.generate_content(model=self.model_id, contents=user, config=config)
        except errors.APIError as e:
            code = getattr(e, "code", None)
            raise LLMError(self._redact(f"Gemini API 오류 {code}: {e}"),
                           retryable=code in self.RETRYABLE_HTTP, code=code) from None
        except (TimeoutError, ConnectionError) as e:
            raise LLMError(self._redact(f"네트워크 오류: {e}"), retryable=True) from None
        except Exception as e:
            name = type(e).__name__
            transient = any(k in name for k in ("Timeout", "Connect", "Network", "Transport"))
            raise LLMError(self._redact(f"{name}: {e}"), retryable=transient) from None
        text = res.text or ""
        if not text.strip():
            # 안전 필터에 막히거나 출력이 잘린 경우. 같은 입력이라 다시 해도 같으므로 재시도하지 않음
            raise LLMError("LLM이 빈 응답을 돌려줬습니다.")
        return text

    def _redact(self, message: str) -> str:
        return message.replace(self._api_key, "***") if self._api_key else message


class FakeLLM(LLM):
    """정해 둔 응답을 차례로 돌려주는 가짜 LLM. 받은 프롬프트를 기록해서 테스트가 확인할 수 있게 합니다."""

    def __init__(self, *responses, model_id: str = "fake-llm"):
        self.model_id = model_id
        self.responses = list(responses)
        self.calls: list[tuple[str, str]] = []     # (system, user)

    def generate(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        r = self.responses.pop(0) if self.responses else '{"answer": "", "used_sources": [], "enough_evidence": false}'
        if isinstance(r, Exception):
            raise r
        return r
