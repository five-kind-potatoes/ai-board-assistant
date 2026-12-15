"""MCP 서버 진입점.

    python -m mcp_server.server            # Streamable HTTP, 0.0.0.0:8000/mcp (docker compose의 mcp 서비스)
    python -m mcp_server.server --stdio    # stdio (MCP Inspector나 Claude Desktop에서 직접 띄울 때)

구조
- build_server(deps)가 서버 객체를 만들고 tool을 등록합니다. 테스트는 이 객체를 mcp.Client(server)에 그대로 넘겨
  네트워크 없이 진짜 MCP 프로토콜(list_tools, call_tool)로 호출합니다.
- LoggedMCPServer.call_tool이 "모든 tool 호출이 지나가는 한 곳"입니다. 여기서
  ① 호출 로그(logs/mcp_tools.jsonl)를 남기고 ② 모든 실패를 {error, message} 형식으로 바꿉니다.
  SDK의 스키마 검증에서 떨어진 호출, 없는 tool 이름도 여기를 지나가므로 빠짐없이 기록됩니다.
"""
import argparse
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import ValidationError

from app.market import TickerCache
from mcp_server.errors import ToolFailure, error_json
from mcp_server.tool_log import ToolCallLogger, result_count

logger = logging.getLogger(__name__)

# 모든 tool은 읽기 전용입니다. 클라이언트(Agent, Inspector)는 이 힌트를 보고 "실행해도 안전한 tool"로 다룰 수 있습니다.
# 단, 힌트일 뿐이라 실제로 안전한지는 서버 코드(쓰기 함수를 부르지 않음)가 보장합니다.
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
READ_ONLY_EXTERNAL = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)


@dataclass
class Deps:
    """tool이 쓰는 바깥 자원. 테스트에서는 가짜로 바꿔 끼웁니다 (업비트·Gemini를 부르지 않도록)."""
    ticker_cache: Any = field(default_factory=TickerCache)
    similar_search: Any = None          # 기본값은 build_server에서 SimilarSearch() (Gemini 임베딩 + Chroma)


def _classify(exc: Exception, tool: str) -> tuple[str, str, str | None]:
    """예외 → (오류 코드, 호출한 쪽에 보낼 메시지, 로그에만 남길 상세)."""
    cause = exc.__cause__
    if isinstance(cause, ToolFailure):                        # tool이 일부러 알린 실패
        return cause.code, cause.message, None
    if isinstance(cause, ValidationError):                    # SDK 스키마 검증 실패 (1겹)
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or '(전체)'}: {e['msg']}" for e in cause.errors())
        return "invalid_input", f"입력값이 스키마에 맞지 않습니다. {problems}", None
    if isinstance(exc, UnexpectedToolError) or not isinstance(exc, ToolError):
        # 크래시: 내부 내용은 로그에만 남기고 밖으로는 일반 문장만 보냄
        return "internal", f"{tool} 실행 중 서버 내부 오류가 났습니다.", repr(cause or exc)
    if cause is None and str(exc).startswith("Unknown tool"):
        return "not_found", f"알 수 없는 tool입니다: {tool}", None
    return "internal", str(exc), repr(cause) if cause else None


class LoggedMCPServer(MCPServer):
    def __init__(self, *args, tool_logger: ToolCallLogger | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tool_logger = tool_logger or ToolCallLogger()

    async def call_tool(self, name: str, arguments: dict[str, Any], context=None):
        call_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        elapsed = lambda: int((time.perf_counter() - started) * 1000)   # noqa: E731
        try:
            result = await super().call_tool(name, arguments, context)
        except Exception as exc:                               # SDK가 ToolError/UnexpectedToolError로 감싸서 올려 줌
            code, message, detail = _classify(exc, name)
            self.tool_logger.write(call_id=call_id, tool=name, args=arguments, status="error",
                                   duration_ms=elapsed(), error_code=code, error_message=message, detail=detail)
            if detail:
                logger.error("tool %s 내부 오류 (call_id=%s): %s", name, call_id, detail)
            return CallToolResult(
                content=[TextContent(type="text", text=error_json(code, message))],
                structured_content={"error": code, "message": message},
                is_error=True,
            )
        self.tool_logger.write(call_id=call_id, tool=name, args=arguments, status="ok",
                               duration_ms=elapsed(), count=result_count(getattr(result, "structured_content", None)))
        return result


INSTRUCTIONS = (
    "코인 뉴스 게시판의 tool입니다. 모든 tool은 읽기 전용입니다. "
    "실패하면 결과가 {\"error\": 코드, \"message\": 설명}입니다. invalid_input이면 입력을 고쳐 다시 호출하고, "
    "upstream_unavailable이나 rate_limited면 같은 호출을 반복하지 말고 실패 이유를 답변에 적으세요."
)


def build_server(deps: Deps | None = None, tool_logger: ToolCallLogger | None = None) -> LoggedMCPServer:
    from mcp_server.tools import market, posts, writing

    deps = deps or Deps()
    if deps.similar_search is None:
        deps.similar_search = writing.SimilarSearch()
    server = LoggedMCPServer("coin-feed-board", instructions=INSTRUCTIONS, tool_logger=tool_logger)
    posts.register(server, deps, READ_ONLY)
    market.register(server, deps, READ_ONLY_EXTERNAL)    # 업비트(바깥 세상)를 읽으므로 open_world
    writing.register(server, deps, READ_ONLY_EXTERNAL)   # Gemini 임베딩을 부름
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="코인 피드 게시판 MCP 서버")
    parser.add_argument("--stdio", action="store_true", help="stdio로 실행 (기본은 Streamable HTTP)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv()                                   # 도커 밖에서 실행할 때 .env를 읽음
    except ImportError:
        pass
    # stdio 모드에서는 stdout이 MCP 메시지 통로라서, 우리 로그는 반드시 stderr(기본값)로만 보냅니다.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    from db.repository import create_all
    from db.session import init_engine
    init_engine()                                       # 웹과 같은 SQLite 파일 (DATABASE_PATH)
    create_all()                                        # web보다 먼저 떠도 테이블이 있도록 (이미 있으면 그대로)

    server = build_server()
    if args.stdio:
        server.run("stdio")
    else:
        logger.info("MCP 서버 시작: http://%s:%d/mcp", args.host, args.port)
        server.run("streamable-http", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
