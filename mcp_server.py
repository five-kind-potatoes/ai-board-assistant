"""감자밭 MCP 서버: 감자밭 기능을 AI가 부를 수 있는 tool로 내놓아요.

실행 (stdio): MCP 클라이언트가 이 명령으로 서버를 켜고, 입력(stdin)/출력(stdout)으로 요청과 응답을 주고받아요.
    POTATO_MEMBER=Lee python mcp_server.py

- POTATO_MEMBER: 이 서버를 쓰는 팀원 이름. 할 일 tool은 이 사람 것만 다뤄요.
- tool 내용은 services/tools.py에 있고, 여기서는 이름, 설명, 입력 형식을 붙여 등록하기만 해요.
  설명(docstring)과 입력 형식은 tools/list로 클라이언트에 그대로 전해져서, LLM이 언제 어떤 tool을 쓸지 고르는 데 써요.
- 모든 tool 호출은 PotatoMCPServer.call_tool을 지나요. 여기서 실패를 "[코드] 안내 문장"으로 맞추고,
  성공이든 실패든 tool_logs에 남겨요. SDK가 입력 형식(JSON Schema)에서 막은 호출도 여기서 기록돼요.
- ⚠️ stdout은 MCP 메시지가 오가는 통로예요. 여기서 print()를 쓰면 메시지가 깨져요. 확인용 출력은 logging(stderr)으로 해요.
"""
from pathlib import Path

from dotenv import load_dotenv

# 클라이언트가 다른 폴더에서 켜도 프로젝트의 .env를 읽게 경로를 정해 줘요
load_dotenv(Path(__file__).resolve().parent / ".env")

import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from typing import Annotated, Literal  # noqa: E402

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from mcp_types import ToolAnnotations  # noqa: E402
from pydantic import Field, ValidationError  # noqa: E402

from repositories import tool_logs  # noqa: E402
from services import tools  # noqa: E402

log = logging.getLogger("potato_mcp")

# 누가 이 서버를 띄웠는지 (9단계 에이전트는 "agent"와 실행 id를 넘겨요). 없으면 "mcp"로 남겨요
CALLER_ENV = "POTATO_CALLER"
RUN_ID_ENV = "POTATO_RUN_ID"


# ---------- 오류 응답과 호출 로그 ----------

# 자주 나오는 pydantic 오류 종류를 한국어로 (없는 종류는 영어 메시지 그대로)
_SCHEMA_MESSAGES = {
    "missing": "필수 값이에요",
    "int_parsing": "숫자여야 해요",
    "int_type": "숫자여야 해요",
    "string_type": "글자여야 해요",
    "bool_parsing": "true나 false여야 해요",
    "bool_type": "true나 false여야 해요",
    "greater_than_equal": "{ge} 이상이어야 해요",
    "less_than_equal": "{le} 이하여야 해요",
}


def _schema_error_message(exc):
    """SDK가 입력 형식 검사에서 낸 pydantic 오류를 짧은 안내 문장으로 바꿔요."""
    if isinstance(exc, ValidationError):
        parts = []
        for e in exc.errors():
            field = ".".join(str(p) for p in e["loc"]) or "입력"
            parts.append(f"{field}: {_SCHEMA_MESSAGES.get(e['type'], e['msg']).format(**e.get('ctx', {}))}")
        return "입력 형식이 맞지 않아요. " + "; ".join(parts)
    return "입력 형식이 맞지 않아요."


def _summary(result):
    """로그에 남길 결과 요약. 목록은 개수만, 짧은 값만 남겨요 (결과 전체는 남기지 않아요)."""
    try:
        data = json.loads(result.content[0].text)
    except (AttributeError, IndexError, TypeError, ValueError):
        return None
    def short(value):
        return isinstance(value, (bool, int, float)) or (isinstance(value, str) and len(value) <= 30)

    summary = {}
    for key, value in data.items():
        if isinstance(value, list):
            summary[key] = f"{len(value)}개"
        elif isinstance(value, dict):  # 예: add_todo의 added, set_todo_done의 updated
            summary[key] = {k: v for k, v in value.items() if short(v)}
        elif short(value):
            summary[key] = value
    return summary


def _write_log(entry):
    """로그를 못 남겨도 tool 결과는 그대로 돌려줘요."""
    try:
        tool_logs.add(entry)
    except Exception:  # noqa: BLE001 - DB 문제로 tool이 실패하면 안 돼요
        log.exception("tool_logs에 남기지 못했어요")


class PotatoMCPServer(MCPServer):
    async def call_tool(self, name, arguments, context=None):
        started = time.perf_counter()
        entry = {"source": os.getenv(CALLER_ENV) or "mcp", "tool": name,
                 "member": os.getenv(tools.MEMBER_ENV, ""), "arguments": arguments}
        if os.getenv(RUN_ID_ENV):  # 에이전트가 띄운 서버면, 어느 실행에서 부른 건지 남겨요
            entry["run_id"] = os.getenv(RUN_ID_ENV)
        try:
            result = await super().call_tool(name, arguments, context)
        except Exception as exc:
            failure = self._to_failure(name, exc)
            entry.update(ok=False, error_code=failure.code, error_message=failure.message)
            _write_log({**entry, "duration_ms": round((time.perf_counter() - started) * 1000)})
            raise failure from exc

        entry.update(ok=True, summary=_summary(result))
        _write_log({**entry, "duration_ms": round((time.perf_counter() - started) * 1000)})
        return result

    def _to_failure(self, name, exc):
        """어떤 실패든 ToolFailure(코드, 안내 문장)로 맞춰요."""
        cause = exc.__cause__
        if isinstance(exc, tools.ToolFailure):
            return exc
        if isinstance(cause, tools.ToolFailure):
            return cause
        if self._tool_manager.get_tool(name) is None:
            return tools.ToolFailure(tools.NOT_FOUND, f"'{name}' tool은 없어요. tools/list로 확인해 주세요.")
        if type(exc) is ToolError:  # SDK가 입력 형식에서 막았어요
            return tools.ToolFailure(tools.INVALID_INPUT, _schema_error_message(cause))
        # 예상하지 못한 오류: 내부 내용은 서버 로그(stderr)에만 남기고 클라이언트에는 숨겨요
        log.error("tool %s 실행 중 오류", name, exc_info=cause or exc)
        return tools.ToolFailure(tools.INTERNAL, "서버에서 문제가 생겼어요. 잠시 뒤에 다시 해 주세요.")


# ---------- tool 등록 ----------

mcp = PotatoMCPServer(
    name="potato-field",
    instructions=("감자밭: 팀 협업 기록 서비스. 내 할 일을 보고, 더하고, 체크할 수 있고, 이번 스프린트 정보와 "
                  "팀 기록(회고 글, 댓글, 팀 회고, 코어타임, GitHub 토론)을 찾아볼 수 있어요. "
                  "회고 게시판의 글을 열어 보고, 새 글 초안과 비슷한 글을 찾고, 태그 후보를 받을 수도 있어요. "
                  "팀 기록으로 답할 때는 근거 링크를 같이 보여 주고, 특정 팀원을 평가하지 말고 팀 단위의 사실로 말해 주세요."),
)

READ_ONLY = ToolAnnotations(readOnlyHint=True)


@mcp.tool(annotations=READ_ONLY)
def get_my_todos(
    date: Annotated[str | None, Field(description="볼 날짜 (YYYY-MM-DD). 비우면 오늘")] = None,
) -> dict:
    """내 할 일 목록을 봐요. 번호(1부터), 할 일 텍스트, 완료 여부, 완료 개수를 돌려줘요.
    "오늘 할 일 뭐였지?", "어제 할 일 다 했나?" 같은 요청에 써요. 할 일을 체크하기 전에도 먼저 불러서 번호와 텍스트를 확인해요."""
    return tools.get_my_todos(date)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False))
def add_todo(
    text: Annotated[str, Field(description="할 일 내용 (100자 이내)")],
) -> dict:
    """오늘 할 일 목록 끝에 할 일을 하나 더해요. 하루 30개까지예요.
    "이거 오늘 할 일에 넣어 줘" 같은 요청에 써요."""
    return tools.add_todo(text)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True))
def set_todo_done(
    number: Annotated[int, Field(ge=1, description="get_my_todos에서 본 할 일 번호 (1부터)")],
    text: Annotated[str, Field(description="그 번호의 할 일 텍스트 (get_my_todos에서 본 그대로)")],
    done: Annotated[bool, Field(description="true면 완료로 체크, false면 체크 해제")] = True,
) -> dict:
    """오늘 할 일을 완료로 체크하거나 해제해요. 번호와 텍스트가 둘 다 맞을 때만 바꿔요.
    그사이 목록이 바뀌어 맞지 않으면 CONFLICT 오류가 나요. 그때는 get_my_todos로 다시 확인해요.
    "○○ 끝났어, 체크해 줘" 같은 요청에 써요."""
    return tools.set_todo_done(number, text, done)


@mcp.tool(annotations=READ_ONLY)
def get_current_sprint() -> dict:
    """이번 스프린트의 번호, 기간, 목표, 메모, 팀원별 역할과
    지난 스프린트 팀 회고에서 정한 Try(이번에 해 보기로 한 것)를 돌려줘요.
    "이번 스프린트 목표가 뭐지?", "이번에 해 보기로 한 게 뭐였지?" 같은 요청에 써요."""
    return tools.get_current_sprint()


SourceType = Literal["post", "comment", "sprint_retro", "core_time", "discussion"]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
def search_records(
    query: Annotated[str, Field(description="찾을 내용. 질문의 핵심 낱말 위주로 짧게 써요 (예: '지각비 규칙', '로그인 방식'). 비슷한 말을 덧붙여 늘리면 오히려 잘 못 찾아요 (200자 이내)")],
    k: Annotated[int, Field(ge=1, le=20, description="가져올 조각 수 (1~20)")] = 5,
    since: Annotated[str | None, Field(description="이 날짜부터 (YYYY-MM-DD, 그날 포함). 비우면 처음부터")] = None,
    until: Annotated[str | None, Field(description="이 날짜까지 (YYYY-MM-DD, 그날 포함). 비우면 오늘까지")] = None,
    source_types: Annotated[list[SourceType] | None, Field(
        description="찾을 원본 종류: post(회고 글), comment(댓글), sprint_retro(스프린트 팀 회고), core_time(코어타임), discussion(GitHub 토론: 회의록, 특강 정리, 공지). 비우면 전부")] = None,
) -> dict:
    """팀이 남긴 기록(회고 글, 댓글, 스프린트 팀 회고, 코어타임, GitHub 토론)에서 질문과 뜻이 비슷한 조각을 찾아요 (임베딩 검색).
    조각마다 종류, 날짜, 유사도 점수, 원본 링크, 텍스트를 돌려줘요.
    "로그인 방식 뭐로 정했지?", "배포 관련해서 회고에 뭐라고 했었지?"처럼 팀이 예전에 정하거나 이야기한 것을 물을 때 써요.
    "이번 주에 무슨 이야기를 했지?"처럼 기간이 있으면 since, until로 좁혀요.
    기간이나 종류 없이 찾을 때 관련 있는 조각이 없으면 results가 비고 enough가 false예요. 그때는 지어내지 말고 기록에 없다고 답하세요.
    결과를 근거로 답할 때는 링크를 같이 알려 주세요."""
    return tools.search_records(query, k, since, until, source_types)


# ---------- 게시판 (회고 글) ----------

DRAFT_TITLE = Annotated[str, Field(description="글 초안 제목 (100자 이내, 없으면 빈 문자열)")]
DRAFT_CONTENT = Annotated[str, Field(description="글 초안 본문 (5000자 이내)")]


@mcp.tool(annotations=READ_ONLY)
def get_post(
    post_id: Annotated[str, Field(description="회고 글 id (24자리). 글 링크 /posts/<id>의 마지막 부분")],
) -> dict:
    """회고 글 하나를 열어 봐요. 제목, 작성자, 날짜, 스프린트 기간, 태그, 본문, 댓글 전체를 돌려줘요.
    "이 글 댓글 흐름 정리해 줘"처럼 글 하나를 자세히 볼 때나, search_records·detect_duplicate로 찾은 글의 내용을 확인할 때 써요."""
    return tools.get_post(post_id)


@mcp.tool(annotations=READ_ONLY)
def detect_duplicate(title: DRAFT_TITLE = "", content: DRAFT_CONTENT = "") -> dict:
    """새 회고 글 초안과 비슷한 기존 회고 글을 찾아요 (임베딩 검색, 글 단위).
    글마다 유사도 점수와 미리보기를 주고, 가장 높은 점수로 판단한 결과(verdict: same 거의 같음 / similar 비슷함 / new 새 주제)를 돌려줘요.
    "이 글 올려도 될까?", "비슷한 글 있어?"처럼 새 글을 쓰기 전에 겹치는 글이 있는지 볼 때 써요."""
    return tools.detect_duplicate(title, content)


@mcp.tool(annotations=READ_ONLY)
def suggest_tags(title: DRAFT_TITLE = "", content: DRAFT_CONTENT = "") -> dict:
    """회고 글 초안에 붙일 태그 후보를 줘요. 비슷한 글들이 쓴 태그와, 팀이 자주 쓰는 태그를 개수와 함께 돌려줘요.
    후보 중에서 초안에 맞는 것을 골라 추천하세요. 같은 뜻의 태그가 이미 있으면 새로 만들지 말고 있는 태그를 쓰세요."""
    return tools.suggest_tags(title, content)


if __name__ == "__main__":
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    mcp.run()  # 기본이 stdio예요
