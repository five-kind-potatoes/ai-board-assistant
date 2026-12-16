"""Agent 1단계: Agent가 쓸 수 있는 tool 목록과 실행 창구.

tool은 두 곳에서 옵니다.
- MCP tool 6개: mcp 컨테이너(http://mcp:8000/mcp)에 있는 tool. list_tools로 이름·설명·입력 스키마를 받아 옵니다.
- 로컬 tool 2개: 웹 프로세스 안에서 바로 실행하는 파이썬 함수.
    ask_board          RAG(rag/service.py)를 그대로 부름. 인용 검증·분당 제한·캐시를 재사용 (결정 8)
    reply_out_of_scope 게시판과 무관한 질문. runner가 고정 문장으로 바로 끝냄 (Gemini 재호출 0번)

Gemini 입장에서는 둘이 똑같이 "이름 + 설명 + 입력 스키마"입니다. 어느 쪽에서 왔는지는 Toolbox만 압니다.

이 파일의 또 다른 일: tool 결과를 "Gemini에 보낼 만큼만" 줄이기(trim). 결과가 길면 입력 토큰(무료 한도)이 늘고,
필요 없는 필드가 많을수록 LLM이 엉뚱한 값을 집어 쓸 확률도 올라갑니다 (결정 5).
"""
import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

# ---------------------------------------------------------------------------
# 오류 코드: MCP 서버(mcp_server/errors.py)와 같은 5개 + Agent 쪽에서 생기는 not_allowed
#   복구 가능(RECOVERABLE): Gemini에 이유를 돌려주고 1번만 다시 고르게 함 (결정 4)
#   치명적(FATAL): 다시 해도 같으므로 즉시 루프 종료, 고정 문장으로 답함
# ---------------------------------------------------------------------------
RECOVERABLE = {"invalid_input", "not_found", "not_allowed"}
FATAL = {"upstream_unavailable", "internal", "rate_limited"}

OUT_OF_SCOPE = "reply_out_of_scope"


@dataclass
class ToolSpec:
    """Gemini에 넘기는 tool 정의 1개 (function declaration)."""
    name: str
    description: str
    input_schema: dict
    source: str                      # "mcp" | "local"


@dataclass
class ToolOutcome:
    """tool 실행 결과 1개. ok=False면 error/message가 채워집니다."""
    ok: bool
    data: Any = None                 # 성공 시 tool이 돌려준 dict (줄이기 전 원본)
    error: str | None = None
    message: str | None = None
    duration_ms: int = 0

    @property
    def fatal(self) -> bool:
        return not self.ok and self.error not in RECOVERABLE


# ---------------------------------------------------------------------------
# 로컬 tool 정의. 설명은 "언제 쓰는지 + 언제 쓰지 말지"를 구체적으로 (결정 3)
# ---------------------------------------------------------------------------
ASK_BOARD = ToolSpec(
    name="ask_board",
    description=(
        "게시판에 저장된 뉴스·분석글을 근거로 질문에 답합니다 (RAG: 의미 검색 + 출처 번호가 붙은 답변). "
        "\"ETF 자금 유입 관련 뉴스 알려줘\", \"이번 규제 이슈가 뭐야?\"처럼 글 내용을 설명·요약해야 할 때 쓰세요. "
        "답변은 과거에 올라온 글 기준이라 sources의 created_at(작성일)을 함께 보여 주세요. "
        "쓰지 마세요: 현재 시세(get_price), 개수·비율 통계(get_sentiment_stats), 특정 글 ID의 상세(get_post), "
        "새 글 초안의 중복 검사(detect_duplicate)."
    ),
    input_schema={
        "type": "object",
        "properties": {"question": {"type": "string", "maxLength": 500,
                                    "description": "게시판에 물어볼 질문 한 문장 (한국어)"}},
        "required": ["question"],
    },
    source="local",
)

REPLY_OUT_OF_SCOPE = ToolSpec(
    name=OUT_OF_SCOPE,
    description=(
        "코인 뉴스 게시판과 관계없는 요청(인사, 잡담, 코딩, 다른 분야 질문)이거나, 투자 권유·가격 예측을 "
        "요구하는 요청일 때만 고르세요. 고르면 정해진 안내 문장으로 대화가 끝납니다. "
        "게시판 글·시세·통계로 답할 수 있으면 이 tool을 고르지 마세요."
    ),
    input_schema={
        "type": "object",
        "properties": {"kind": {"type": "string", "enum": ["greeting", "unrelated", "investment_advice"],
                                "description": "greeting=인사, unrelated=게시판과 무관, investment_advice=매수·매도 권유나 예측 요구"}},
        "required": ["kind"],
    },
    source="local",
)

# 화면(mode)별로 쓸 수 있는 tool. 여기 없는 tool을 Gemini가 부르면 코드가 실행하지 않고 거절합니다 (결정 3).
#   chat:        챗봇 팝업. 모든 tool (어떤 tool을 고르느냐가 곧 요청 유형 분류, 결정 2)
#   check_draft: 작성 화면 "AI로 점검". 초안 점검에 필요한 4개만
ALLOWED = {
    "chat": None,                                                   # None = 전부 허용
    "check_draft": {"detect_duplicate", "get_post", "suggest_tags", "get_price"},
}


def allowed_specs(specs: dict[str, ToolSpec], mode: str) -> list[ToolSpec]:
    allow = ALLOWED[mode]
    return [s for n, s in specs.items() if allow is None or n in allow]


# ---------------------------------------------------------------------------
# 결과 줄이기 (trim). 원본은 로그·검증에 쓰고, Gemini에는 줄인 것만 보냅니다.
# ---------------------------------------------------------------------------
def _cut(text, n: int):
    if not isinstance(text, str):
        return text
    return text if len(text) <= n else text[:n] + "…"


def _pick(d: dict, keys) -> dict:
    return {k: d[k] for k in keys if k in d}


def trim_result(name: str, data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    if name == "search_posts":
        return {"count": data.get("count"),
                "posts": [_pick(p, ("id", "title", "summary", "coins", "tags", "sentiment", "comment_count", "created_at"))
                          for p in data.get("posts", [])]}
    if name == "get_post":
        out = _pick(data, ("id", "title", "summary", "coins", "tags", "sentiment", "sentiment_reason",
                           "author", "created_at", "comments_omitted"))
        out["body"] = _cut(data.get("body"), 1500)          # 4000자 본문 전체는 요약·논쟁 판단에 과함
        out["comments"] = [{"author": c.get("author"), "body": _cut(c.get("body"), 200), "created_at": c.get("created_at")}
                           for c in data.get("comments", [])[-20:]]
        return out
    if name == "get_price":
        return {**_pick(data, ("currency", "fetched_at", "stale", "change_basis")),
                "prices": [_pick(p, ("symbol", "name", "price", "change_pct", "high", "low")) for p in data.get("prices", [])]}
    if name == "detect_duplicate":
        return {**_pick(data, ("duplicate_level", "recommendation")),
                "candidates": [_pick(c, ("post_id", "title", "similarity", "level")) for c in data.get("candidates", [])]}
    if name == "ask_board":
        return _pick(data, ("answer", "insufficient_evidence", "sources"))
    return data                                               # get_sentiment_stats, suggest_tags: 이미 작음


# ---------------------------------------------------------------------------
# Toolbox: 이름으로 tool을 실행하는 단 하나의 창구
# ---------------------------------------------------------------------------
LocalFn = Callable[[dict], Awaitable[Any]]


@dataclass
class Toolbox:
    """mcp_client: 열려 있는 mcp.Client (테스트는 서버 객체에 직접 붙인 Client).
    local: 로컬 tool 이름 → async 함수(args) → dict. 실패는 LocalToolError로 알립니다."""
    mcp_client: Any
    local: dict[str, LocalFn] = field(default_factory=dict)
    specs: dict[str, ToolSpec] = field(default_factory=dict)

    async def load(self, local_specs: list[ToolSpec]) -> "Toolbox":
        """MCP 서버에서 tool 목록을 받아 로컬 tool과 합칩니다. 요청마다 1번 (목록이 바뀌어도 바로 반영)."""
        for t in (await self.mcp_client.list_tools()).tools:
            self.specs[t.name] = ToolSpec(t.name, t.description or "", t.input_schema, "mcp")
        for s in local_specs:
            self.specs[s.name] = s
        return self

    async def call(self, name: str, args: dict) -> ToolOutcome:
        spec = self.specs.get(name)
        if spec is None:
            return ToolOutcome(False, error="not_found", message=f"알 수 없는 tool입니다: {name}")
        if spec.source == "local":
            try:
                return ToolOutcome(True, data=await self.local[name](args))
            except LocalToolError as e:
                return ToolOutcome(False, error=e.code, message=e.message)
        try:
            result = await self.mcp_client.call_tool(name, args)
        except Exception as e:                                # MCP 서버가 꺼져 있음, 연결 끊김
            return ToolOutcome(False, error="upstream_unavailable", message=f"MCP 서버에 연결할 수 없습니다 ({type(e).__name__}).")
        # 우리 MCP 서버는 결과를 JSON 텍스트 1개로 돌려줍니다 (dict 반환이라 structured_content는 비어 있음)
        text = result.content[0].text if result.content else "{}"
        try:
            data = json.loads(text)
        except ValueError:
            data = {"text": text}
        if result.is_error:
            return ToolOutcome(False, error=data.get("error", "internal"), message=data.get("message", text))
        return ToolOutcome(True, data=data)


class LocalToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message
