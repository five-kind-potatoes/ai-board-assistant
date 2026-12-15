"""MCP 클라이언트: 에이전트가 MCP 서버에 붙어서 tool 목록을 보고, tool을 부를 때 써요.

- 감자밭 MCP 서버(mcp_server.py)는 stdio 방식이라, 에이전트가 실행될 때마다 자식 프로세스로 띄우고 끝나면 꺼요.
- 서버에 넘기는 환경 변수는 SDK가 고른 안전한 것(PATH, HOME 등)과 여기서 넘긴 것뿐이에요.
  서버는 나머지(.env의 DB, OpenAI 키)를 스스로 .env에서 읽어요.
- GitHub MCP 서버(GitHub 공식, 원격 HTTP)도 여기서 붙여요 (9-3).
  - 읽기 전용(X-MCP-Readonly)으로, PR과 이슈 toolset만 켜서 붙어요. 토큰은 .env의 GITHUB_TOKEN이에요.
  - 서버가 주는 tool 중 GITHUB_TOOLS에 적은 것만 에이전트에게 줘요.
  - owner, repo는 LLM에게 받지 않고 .env의 GITHUB_REPO로 채워요. 그래서 팀 저장소만 읽어요.
  - GitHub 결과는 길어서, LLM에게 주기 전에 필요한 필드만 남겨요 (slim_github_result).
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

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


# ---------- GitHub MCP 서버 ----------

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"
GITHUB_TOOLSETS = "pull_requests,issues"
GITHUB_TOOLS = ["list_pull_requests", "list_issues"]  # 에이전트에게 줄 GitHub tool
GITHUB_FIXED_ARGS = ("owner", "repo")                 # LLM에게 받지 않고 우리가 채우는 입력
GITHUB_HIDDEN_ARGS = ("page", "after")                # 페이지 넘기기는 보여 주지 않아요 (앞 GITHUB_ITEMS_MAX개로 충분해요)
GITHUB_ITEMS_MAX = 20                                 # LLM에게 넘기는 PR·이슈 수


class GitHubUnavailable(Exception):
    """GitHub에 붙을 수 없을 때 (토큰이나 저장소 설정이 없을 때). 메시지는 답변과 화면에 그대로 써요."""


def github_repo():
    """.env의 GITHUB_REPO("owner/name") → (owner, name)."""
    value = os.getenv("GITHUB_REPO", "").strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", value):
        raise GitHubUnavailable("GITHUB_REPO(예: five-kind-potatoes/ai-board-assistant)가 없어서 GitHub를 읽지 못했어요.")
    owner, name = value.split("/")
    return owner, name


async def open_github(stack):
    """GitHub MCP 서버에 붙은 Client. stack(AsyncExitStack)이 닫힐 때 연결도 닫혀요."""
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if not token:
        raise GitHubUnavailable("GITHUB_TOKEN이 없어서 GitHub를 읽지 못했어요.")
    github_repo()
    http = await stack.enter_async_context(create_mcp_http_client(headers={
        "Authorization": f"Bearer {token}",
        "X-MCP-Toolsets": GITHUB_TOOLSETS,
        "X-MCP-Readonly": "true",
    }))
    return await stack.enter_async_context(Client(streamable_http_client(GITHUB_MCP_URL, http_client=http)))


def github_tool_for_llm(tool):
    """GitHub tool을 OpenAI 형식으로 바꾸면서, owner와 repo 입력은 빼요 (우리가 채워요)."""
    spec = to_openai_tool(tool)
    schema = json.loads(json.dumps(spec["parameters"]))  # 원본을 건드리지 않게 복사
    for key in GITHUB_FIXED_ARGS + GITHUB_HIDDEN_ARGS:
        schema.get("properties", {}).pop(key, None)
    schema["required"] = [r for r in schema.get("required", [])
                          if r not in GITHUB_FIXED_ARGS + GITHUB_HIDDEN_ARGS]
    owner, name = github_repo()
    spec["parameters"] = schema
    spec["description"] = f"(GitHub 저장소 {owner}/{name}) " + spec["description"]
    return spec


def with_github_repo(arguments):
    owner, name = github_repo()
    return {**arguments, "owner": owner, "repo": name}


def _days_since(value):
    try:
        then = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - then).days


def _pick(item, *keys):
    for key in keys:
        if item.get(key) not in (None, ""):
            return item[key]
    return None


def _slim_item(item):
    """PR·이슈 하나에서 브리핑에 쓰는 것만 남겨요. 작성자, 담당자 같은 사람 정보는 넘기지 않아요 (팀 단위로 말하려고)."""
    created = _pick(item, "created_at", "createdAt")
    updated = _pick(item, "updated_at", "updatedAt")
    labels = item.get("labels") or []
    if isinstance(labels, dict):  # GraphQL 모양 {"nodes": [...]}
        labels = labels.get("nodes", [])
    slim = {
        "number": item.get("number"),
        "title": item.get("title"),
        "state": _pick(item, "state"),
        "draft": item.get("draft", item.get("isDraft")),
        "created_at": created,
        "updated_at": updated,
        "days_open": _days_since(created) if created else None,
        "days_since_update": _days_since(updated) if updated else None,
        "labels": [lb.get("name") if isinstance(lb, dict) else lb for lb in labels],
        "url": _pick(item, "html_url", "url"),
    }
    if "requested_reviewers" in item:
        slim["review_requested"] = len(item.get("requested_reviewers") or [])
    return {k: v for k, v in slim.items() if v not in (None, [], "")}


def _find_items(data):
    """결과에서 PR·이슈 목록을 찾아요 (REST는 목록 그대로, GraphQL은 {"issues": [...]} 같은 모양이에요)."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and (not value or (isinstance(value[0], dict) and "number" in value[0])):
                return value
            found = _find_items(value) if isinstance(value, dict) else None
            if found:
                return found
    return None


# 브리핑에 맞춰 정렬해요: PR은 열린 지 오래된 순, 이슈는 마지막 업데이트가 오래된 순 (멈춘 것부터)
_SORT_KEY = {"list_pull_requests": "created_at", "list_issues": "updated_at"}


def slim_github_result(text, tool_name=None):
    """GitHub tool 결과(JSON 텍스트)를 줄여요. 모양을 모르면 앞부분만 잘라서 넘겨요."""
    items = _find_items(parse_json(text))
    if items is None:
        return text[:4000]
    slim = [_slim_item(i) for i in items if isinstance(i, dict)]
    sort_key = _SORT_KEY.get(tool_name)
    if sort_key:
        slim.sort(key=lambda i: i.get(sort_key) or "9999")
    owner, name = github_repo()
    for item in slim:  # 이슈 결과에는 링크가 없어서 번호로 만들어요 (issues/번호는 PR이어도 열려요)
        if "url" not in item and item.get("number"):
            item["url"] = f"https://github.com/{owner}/{name}/issues/{item['number']}"
    order = {"created_at": "열린 지 오래된 순", "updated_at": "마지막 업데이트가 오래된 순"}.get(sort_key, "")
    note = f"{order}이에요. " if order else ""
    if len(slim) > GITHUB_ITEMS_MAX:
        note += f"이번에 받은 {len(slim)}개 중 앞 {GITHUB_ITEMS_MAX}개만 보여 줘요. 이걸로 충분하니 다시 부르지 말고 답하세요."
    return json.dumps({"count": len(slim), "items": slim[:GITHUB_ITEMS_MAX], "note": note.strip()},
                      ensure_ascii=False)

