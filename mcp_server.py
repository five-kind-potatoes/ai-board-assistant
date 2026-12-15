"""감자밭 MCP 서버: 감자밭 기능을 AI가 부를 수 있는 tool로 내놓아요.

실행 (stdio): MCP 클라이언트가 이 명령으로 서버를 켜고, 입력(stdin)/출력(stdout)으로 요청과 응답을 주고받아요.
    POTATO_MEMBER=Lee python mcp_server.py

- POTATO_MEMBER: 이 서버를 쓰는 팀원 이름. 할 일 tool은 이 사람 것만 다뤄요.
- tool 내용은 services/tools.py에 있고, 여기서는 이름, 설명, 입력 형식을 붙여 등록하기만 해요.
  설명(docstring)과 입력 형식은 tools/list로 클라이언트에 그대로 전해져서, LLM이 언제 어떤 tool을 쓸지 고르는 데 써요.
- ⚠️ stdout은 MCP 메시지가 오가는 통로예요. 여기서 print()를 쓰면 메시지가 깨져요. 확인용 출력은 logging(stderr)으로 해요.
"""
from pathlib import Path

from dotenv import load_dotenv

# 클라이언트가 다른 폴더에서 켜도 프로젝트의 .env를 읽게 경로를 정해 줘요
load_dotenv(Path(__file__).resolve().parent / ".env")

from typing import Annotated  # noqa: E402

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp_types import ToolAnnotations  # noqa: E402
from pydantic import Field  # noqa: E402

from services import tools  # noqa: E402

mcp = MCPServer(
    name="potato-field",
    instructions="감자밭: 팀 협업 기록 서비스. 내 할 일과 이번 스프린트 정보를 볼 수 있어요.",
)

READ_ONLY = ToolAnnotations(readOnlyHint=True)


@mcp.tool(annotations=READ_ONLY)
def get_my_todos(
    date: Annotated[str | None, Field(description="볼 날짜 (YYYY-MM-DD). 비우면 오늘")] = None,
) -> dict:
    """내 할 일 목록을 봐요. 번호(1부터), 할 일 텍스트, 완료 여부, 완료 개수를 돌려줘요.
    "오늘 할 일 뭐였지?", "어제 할 일 다 했나?" 같은 요청에 써요."""
    return tools.get_my_todos(date)


@mcp.tool(annotations=READ_ONLY)
def get_current_sprint() -> dict:
    """이번 스프린트의 번호, 기간, 목표, 메모, 팀원별 역할과
    지난 스프린트 팀 회고에서 정한 Try(이번에 해 보기로 한 것)를 돌려줘요.
    "이번 스프린트 목표가 뭐지?", "이번에 해 보기로 한 게 뭐였지?" 같은 요청에 써요."""
    return tools.get_current_sprint()


if __name__ == "__main__":
    mcp.run()  # 기본이 stdio예요
