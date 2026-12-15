"""MCP 클라이언트: 에이전트가 MCP 서버에 붙어서 tool 목록을 보고, tool을 부를 때 써요.

- 감자밭 MCP 서버(mcp_server.py)는 stdio 방식이라, 에이전트가 실행될 때마다 자식 프로세스로 띄우고 끝나면 꺼요.
- 서버에 넘기는 환경 변수는 SDK가 고른 안전한 것(PATH, HOME 등)과 여기서 넘긴 것뿐이에요.
  서버는 나머지(.env의 DB, OpenAI 키)를 스스로 .env에서 읽어요.
- 9-3에서 GitHub MCP 서버도 여기서 붙여요.
"""
import json
import re
import sys
from pathlib import Path

from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent

_FAILURE = re.compile(r"^\[([A-Z_]+)\]\s*(.*)$", re.S)


def potato_server(env=None):
    """감자밭 MCP 서버를 켜는 방법."""
    return StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")],
                                 cwd=str(ROOT), env=env or {})


def to_openai_tool(tool):
    """MCP tool 정보(tools/list)를 OpenAI function calling 형식으로 바꿔요.
    이름, 설명, 입력 형식(JSON Schema)을 그대로 옮겨서, LLM이 MCP 서버가 적은 설명을 보고 tool을 골라요."""
    return {
        "type": "function",
        "name": tool.name,
        "description": tool.description or "",
        "parameters": tool.input_schema,
        "strict": False,
    }


def result_text(result):
    """tools/call 결과의 텍스트 (감자밭 서버는 JSON 문자열이나 "[코드] 안내"를 한 덩어리로 줘요)."""
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))


def parse_failure(text):
    """"[코드] 안내 문장"을 (코드, 안내)로. 형식이 다르면 ("UNKNOWN", 텍스트)."""
    match = _FAILURE.match(text.strip())
    return (match.group(1), match.group(2).strip()) if match else ("UNKNOWN", text.strip())


def parse_json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None
