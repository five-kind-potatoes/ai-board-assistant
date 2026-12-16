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
- 화면에서 함께 보내는 맥락(context)이 있어요. 글쓰기 화면의 "AI로 점검"은 글 초안(draft)을, 글 상세 화면의 "AI 요약"은
  보고 있는 글 id(post_id)를 보내요. 요청 문장과 함께 LLM에게 넘겨요.
- 초안 점검(draft_check)은 화면에서 버튼으로 쓰기 좋게 최종 답을 JSON(DRAFT_FORMAT)으로 받아요.
- 데일리 브리핑(briefing)은 GitHub MCP 서버의 tool도 함께 써요 (9-3). 한 실행이 MCP 서버 두 곳에 붙고,
  tool 이름으로 어느 서버에 보낼지 정해요. GitHub에 못 붙으면 GitHub tool만 빠지고 이유를 답에 적어요.
"""
import asyncio
import json
import logging
import os
import re
import time
import uuid
from contextlib import AsyncExitStack
from datetime import date, timedelta

from mcp import Client
from openai import OpenAIError

from repositories import tool_logs
from services import mcp_client, rag
from services import posts as posts_service

log = logging.getLogger(__name__)

MAX_STEPS = 5            # LLM이 tool을 고르는 횟수 한도
MAX_CALLS_PER_TOOL = 3   # 한 실행에서 tool 하나를 부를 수 있는 횟수
NOT_FOUND = rag.NOT_FOUND

# 초안 점검(draft_check)의 최종 답 형식
DRAFT_VERDICTS = {"same": "거의 같은 글 있음", "similar": "비슷한 글 있음", "new": "새 주제", "unknown": "확인하지 못함"}
DRAFT_FORMAT = {
    "type": "json_schema",
    "name": "draft_review",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "verdict": {"type": "string", "enum": list(DRAFT_VERDICTS)},
            "summary": {"type": "string"},
            "recommendation": {"type": "string", "enum": ["new_post", "comment"]},
            "comment_post_id": {"type": "string"},
            "related_post_ids": {"type": "array", "items": {"type": "string"}},
            "suggested_title": {"type": "string"},
            "suggested_tags": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["verdict", "summary", "recommendation", "comment_post_id",
                     "related_post_ids", "suggested_title", "suggested_tags"],
        "additionalProperties": False,
    },
}

# 요청 유형. tools는 이 유형에서 LLM에게 보여 줄 MCP tool이에요 (나머지 유형은 9-3부터 더해요)
REQUEST_TYPES = {
    "question": {
        "label": "기록 질문",
        "when": ("팀이 예전에 정하거나 이야기한 것, 팀이 공부하거나 들은 내용(코어타임 회의록, 특강 정리), 팀 규칙·공지를 묻는 요청 "
                 "(회고 글, 댓글, 스프린트 팀 회고, 코어타임, GitHub 토론)"),
        "tools": ["search_records"],
        "guide": ("search_records로 팀 기록을 찾아 답해. query는 질문의 핵심 낱말로 짧게 써 (예: '지각비 규칙'). "
                  "비슷한 말을 덧붙여 길게 늘리지 마. 결과가 질문과 맞지 않아 보이면 다른 낱말로 한 번 더 찾아봐도 돼."),
    },
    "sprint": {
        "label": "스프린트 현황",
        "when": "이번 스프린트의 기간, 목표, 메모, 역할, 지난 스프린트에서 정한 Try를 묻는 요청",
        "tools": ["get_current_sprint", "search_records"],
        "guide": ("get_current_sprint로 이번 스프린트를 보고 답해. "
                  "Try를 실천했는지처럼 회고 기록이 더 필요할 때만 search_records로 찾아."),
    },
    "draft_check": {
        "label": "초안 점검",
        "when": ("새 회고 글 초안을 올려도 될지, 비슷한 글이 이미 있는지 점검하거나 초안의 제목·태그를 추천해 달라는 요청 "
                 "(글 초안이 함께 오는 경우가 많아요)"),
        "tools": ["detect_duplicate", "get_post", "suggest_tags"],
        "guide": ("1) detect_duplicate로 비슷한 글을 찾아. "
                  "2) verdict가 same이나 similar면 가장 비슷한 글 1~2개를 get_post로 열어서 초안과 정말 겹치는지 확인해. "
                  "3) suggest_tags로 태그 후보를 봐. 4) JSON으로 답해. "
                  "글 초안이 따로 없으면 요청 문장에서 제목과 본문을 뽑아 tool에 넣어.\n"
                  "JSON 항목: verdict는 tool의 판단을 글을 열어 본 결과로 고쳐도 돼 (tool이 실패해서 모르면 unknown). "
                  "summary는 판단과 이유를 해요체 2~4문장으로 (tool이 실패했으면 그 이유도). "
                  "recommendation은 거의 같은 글이 있어 그 글에 댓글로 남기는 게 나으면 comment(그 글 id를 comment_post_id에), "
                  "아니면 new_post(comment_post_id는 빈 문자열). related_post_ids는 실제로 관련 있는 글 id만 3개까지. "
                  "suggested_title은 초안 내용이 잘 드러나는 30자 안팎의 제목. "
                  "suggested_tags는 초안 주제를 드러내는 태그 1~4개, # 없이. 후보에 맞는 태그가 있으면 그걸 쓰고, "
                  "없으면 새로 만들어 (예: 운영체제). summary에는 태그 이야기를 쓰지 마."),
        "output": DRAFT_FORMAT,
    },
    "summary": {
        "label": "글 요약",
        "when": "회고 글 하나의 내용이나 댓글 흐름을 정리해 달라는 요청",
        "tools": ["get_post", "search_records"],
        "guide": ("지금 보고 있는 글 id가 있으면 get_post로 그 글을 열어. 없으면 search_records로 글을 찾고, "
                  "결과 링크 /posts/<id>의 id로 get_post를 불러. "
                  "본문의 요지를 1~2문장, 댓글 흐름(어떤 의견이 나왔고 어떻게 정리됐는지)을 2~3문장으로 정리해. "
                  "댓글이 없으면 없다고 말해. 누가 잘했는지 같은 평가는 하지 마."),
    },
    "briefing": {
        "label": "데일리 브리핑",
        "when": "오늘 브리핑, 오늘 팀 상황 정리, 리뷰를 기다리는 PR이나 멈춘 이슈, 오늘 코어타임 주제 추천을 묻는 요청",
        "tools": ["get_current_sprint", "list_pull_requests", "list_issues"],
        "guide": ("1) get_current_sprint로 이번 스프린트 목표, 남은 날, 지난 Try를 봐. "
                  "2) list_pull_requests로 열린 PR을 봐 (state는 open). draft가 아닌 열린 PR을 리뷰를 기다리는 PR로 봐. "
                  "3) list_issues로 열린 이슈를 봐. 마지막 업데이트가 3일 이상 지난 이슈를 멈춘 이슈로 봐.\n"
                  "답은 아래 다섯 줄로, 각 줄을 '· 제목: 내용' 모양으로 써 (이 유형은 3~6문장 제한을 따르지 않아도 돼).\n"
                  "· 이번 스프린트: 목표와 남은 날 · 리뷰 기다리는 PR: 개수와 오래된 순으로 #번호 제목(며칠째) "
                  "· 멈춘 이슈: 개수와 #번호 제목(며칠째 멈춤) · 지난 Try: 항목과 실천 여부 "
                  "· 오늘 코어타임 주제 제안: 위 내용을 보고 팀이 이야기해 볼 질문 1~2개.\n"
                  "PR과 이슈는 줄마다 5개까지만 쓰고, 더 있으면 '외 N개'로 줄여. 개수는 결과의 count를 쓰고, "
                  "note에 '앞 몇 개만'이라고 있으면 'count개 넘게'라고만 말해 (어떻게 셌는지는 설명하지 마). "
                  "GitHub tool은 각각 한 번씩만 불러. "
                  "사람 이름이나 사람별 개수는 말하지 말고, PR·이슈 번호와 제목으로만 말해. "
                  "없으면 '없어요'라고 하고 지어내지 마. GitHub를 읽지 못했으면 그 줄에 '읽지 못했어요'와 이유를 적어."),
    },
    "report": {
        "label": "기간 리포트",
        "when": "이번 주, 지난주, 이번 스프린트처럼 한 기간 동안 팀이 나눈 이야기를 정리해 달라는 요청 (많이 나온 주제, 정한 것, 남은 고민)",
        "tools": ["search_records", "get_current_sprint"],
        "guide": ("1) 기간을 정해. '이번 주'·'지난주'는 위에 적은 날짜로, '이번 스프린트'는 get_current_sprint의 start_date~end_date로, "
                  "다른 기간을 말하면 그 날짜로. Try 실천 여부도 get_current_sprint로 봐. "
                  "2) search_records를 since, until로 그 기간에 좁히고 k=20으로 불러. query를 바꿔 가며 2~3번 "
                  "(예: '정한 것 결정', '문제 고민 어려움', '배운 것 좋았던 것').\n"
                  "답은 아래 여섯 줄로, 각 줄을 '· 제목: 내용' 모양으로 써 (이 유형은 3~6문장 제한을 따르지 않아도 돼).\n"
                  "· 기간: 시작~끝 · 많이 나온 주제: 2~4개, 주제마다 근거 [번호] · 정한 것: 근거 [번호] "
                  "· 남은 고민: 근거 [번호] · Try 실천 여부 · 다음 코어타임에 이야기해 볼 질문 1개.\n"
                  "그 기간 기록이 없으면 '이 기간 기록이 없어요'라고 하고, 다른 기간 기록으로 채우지 마. "
                  "누가 몇 개 썼는지 세거나 사람끼리 비교하지 마."),
    },
    "other": {
        "label": "그 밖",
        "when": "위 유형에 맞지 않는 요청 (내 할 일 보기나 체크, 글을 대신 저장해 달라는 요청, 잡담, 특정 팀원을 평가해 달라는 요청 등)",
        "tools": [],
        "guide": ("tool 없이 짧게 답해. 지금 AI 매니저가 도울 수 있는 일(팀 기록 질문, 스프린트 현황, "
                  "회고 초안 점검, 글과 댓글 요약, 데일리 브리핑, 기간 리포트)을 알려 줘. "
                  "할 일 보기나 체크는 각자 MCP 클라이언트(Claude Desktop 등)에 연결한 감자밭 할 일 tool로 하라고 안내해. "
                  "특정 팀원을 평가해 달라는 요청에는 평가하지 않는다고 말하고, 팀이 함께 이야기해 볼 질문을 하나 제안해."),
    },
}

CLASSIFY_INSTRUCTIONS = (
    "너는 '감자밭 협업 AI 매니저'의 요청 분류기야. 팀원의 요청을 아래 유형 중 하나로 나눠.\n\n"
    + "\n".join(f"- {name}: {t['when']}" for name, t in REQUEST_TYPES.items())
    + "\n\n개념이나 지식을 묻는 질문(예: 'Chroma 기본 거리 함수가 뭐였지?')도 팀이 회의록이나 특강 정리로 남겨 뒀을 수 있어서 "
      "question으로 나눠. 일반 지식으로 답할 요청으로 보고 other로 나누지 마. "
      "'우리 팀 목표', '팀 규칙', '지각비 규칙'처럼 스프린트를 말하지 않은 팀 전체 목표나 규칙도 공지에 있어서 question이야."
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
오늘 날짜: {today} (이번 주: {this_week}, 지난주: {last_week}, 월~일)
요청 유형: {label}. {guide}

규칙
1. tool 결과에 있는 내용만 말해. 결과로 답할 수 없으면 추측하지 말고 "{not_found}"라고 말해.
2. search_records 결과에는 ref 번호가 있어. 그 결과를 쓴 문장 끝에 [1]처럼 ref 번호를 붙여. 다른 tool 결과에는 번호를 붙이지 마.
   답에 링크(URL)는 쓰지 마. 근거 링크는 화면이 번호와 함께 따로 보여 줘. 주소를 만들어 내지 마.
3. "[BLOCKED]"는 실패가 아니라 더 부르지 말라는 뜻이야. 이미 받은 결과로 답해.
   tool이 실패하면("[코드] 안내") 같은 입력으로 다시 부르지 말고, 최종 답에 무엇을 왜 확인하지 못했는지(안내 문장을 짧게 옮겨서) 한 문장으로 적어.
4. 같은 주제의 결정이 여러 번 있으면 날짜를 비교해서 가장 최근 결정을 먼저 말해.
5. Try의 done은 true면 '해 봤어요', false면 '못 했어요', null이면 '아직 체크 전이에요'라고 말해. tool 이름이나 필드 이름(done, null 등)은 답에 쓰지 마.
6. 특정 팀원을 평가하거나 서로 비교하지 마. 팀 단위의 사실과, 팀이 함께 이야기해 볼 질문으로 말해.
7. 요청 유형 안내에 따로 정한 형식이 없으면 한국어 해요체로 3~6문장 안으로 짧게 답해. 화면에 글자 그대로 보여서 마크다운(**, #, 표)은 쓰지 마."""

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


def _user_input(message, context, draft_limit=None):
    """요청 문장과 화면이 보낸 맥락(보고 있는 글 id, 글 초안)을 LLM에게 줄 글로 합쳐요."""
    context = context or {}
    parts = [message]
    if context.get("post_id"):
        parts.append(f"[지금 보고 있는 글 id] {context['post_id']}")
    draft = context.get("draft")
    if draft:
        content = draft.get("content", "")
        if draft_limit and len(content) > draft_limit:
            content = content[:draft_limit] + "…"
        parts.append(f"[글 초안]\n제목: {draft.get('title') or '(없음)'}\n본문:\n{content}")
    return "\n\n".join(parts)


def classify(message, context=None):
    """요청 유형 분류. {"type", "reason"} (초안은 앞부분만 보여 줘요)"""
    res = _respond(instructions=CLASSIFY_INSTRUCTIONS, input=_user_input(message, context, draft_limit=300),
                   text={"format": CLASSIFY_FORMAT})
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
        self.client = None   # 감자밭 MCP 서버
        self.clients = {}    # tool 이름 → (Client, "potato" | "github")
        self.steps = []      # tool 호출 하나하나 (막힌 호출도)
        self.failures = []   # {"tool", "code", "message"}
        self.sources = []    # search_records 결과. number가 LLM에게 보여 준 ref 번호예요
        self.seen = set()    # (tool, 입력)
        self.posts = {}      # detect_duplicate, get_post로 본 글 {id: 짧은 정보}
        self.opened = []     # get_post로 연 글 id (순서대로)
        self.hit_limit = False

    # --- MCP 서버 연결 ---

    async def connect(self, stack, server_env):
        """이 유형이 쓰는 tool이 있는 서버에 붙고, LLM에게 보여 줄 tool 목록을 돌려줘요.
        못 붙은 서버는 failures에 이유를 남기고 건너뛰어요."""
        tools = []
        potato_names = [n for n in self.allowed if n not in mcp_client.GITHUB_TOOLS]
        github_names = [n for n in self.allowed if n in mcp_client.GITHUB_TOOLS]
        if potato_names:
            try:
                self.client = await stack.enter_async_context(
                    Client(mcp_client.potato_server(_server_env(self.run_id, server_env))))
                listed = await self.client.list_tools()
                for t in listed.tools:
                    if t.name in potato_names:
                        tools.append(mcp_client.to_openai_tool(t))
                        self.clients[t.name] = (self.client, "potato")
            except Exception:  # noqa: BLE001 - 서버에 못 붙어도 실패 이유를 담아 답해요
                log.exception("감자밭 MCP 서버에 붙지 못했어요")
                self.failures.append({"tool": "감자밭 MCP 서버", "code": "UNAVAILABLE",
                                      "message": "감자밭 tool 서버를 켜지 못했어요."})
        if github_names:
            try:
                github = await mcp_client.open_github(stack)
                listed = await github.list_tools()
                for t in listed.tools:
                    if t.name in github_names:
                        tools.append(mcp_client.github_tool_for_llm(t))
                        self.clients[t.name] = (github, "github")
                missing = [n for n in github_names if n not in self.clients]
                if missing:
                    log.warning("GitHub MCP 서버에 없는 tool: %s", missing)
            except mcp_client.GitHubUnavailable as e:
                self.failures.append({"tool": "GitHub", "code": "GITHUB_UNAVAILABLE", "message": str(e)})
            except Exception:  # noqa: BLE001 - 토큰이 틀렸거나 네트워크 문제
                log.exception("GitHub MCP 서버에 붙지 못했어요")
                self.failures.append({"tool": "GitHub", "code": "GITHUB_UNAVAILABLE",
                                      "message": "GitHub MCP 서버에 붙지 못했어요. GITHUB_TOKEN과 네트워크를 확인해 주세요."})
        return tools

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

        client, server = self.clients.get(call.name, (self.client, "potato"))
        step["server"] = server
        if server == "github":  # 팀 저장소만 읽게 owner, repo는 우리가 채워요
            arguments = mcp_client.with_github_repo(arguments)

        started = time.perf_counter()
        try:
            result = await client.call_tool(call.name, arguments)
            text = mcp_client.result_text(result)
            is_error = result.is_error
        except Exception:  # noqa: BLE001 - 서버와의 연결 문제도 tool 실패로 다뤄요
            log.exception("tool %s를 부르지 못했어요", call.name)
            text, is_error = f"[INTERNAL] {'GitHub' if server == 'github' else '감자밭'} 서버와 연결이 끊겼어요.", True
        step["duration_ms"] = round((time.perf_counter() - started) * 1000)

        if is_error:
            code, message = mcp_client.parse_failure(text)
            if server == "github" and code == "UNKNOWN":
                code, message = "GITHUB_ERROR", message[:300]
                text = f"[{code}] {message}"
            step.update(error_code=code, error_message=message)
            self.failures.append({"tool": call.name, "code": code, "message": message})
        else:
            step["ok"] = True
        if server == "github":
            # 감자밭 서버는 스스로 tool_logs에 남기지만, GitHub 서버 호출은 여기서 남겨요
            _write_log({"source": "agent", "server": "github", "run_id": self.run_id, "tool": call.name,
                        "arguments": arguments, "ok": step["ok"], "error_code": step.get("error_code"),
                        "duration_ms": step["duration_ms"]})
            if step["ok"]:
                text = mcp_client.slim_github_result(text, call.name)
        if not step["ok"]:
            return text

        if call.name == "search_records":
            text = self._number_sources(text)
        else:
            self._remember_posts(call.name, mcp_client.parse_json(text))
        return text

    def _remember_posts(self, name, data):
        """화면에 링크로 보여 주려고, tool 결과에 나온 글을 모아 둬요."""
        if not isinstance(data, dict):
            return
        found = data.get("similar_posts", []) if name == "detect_duplicate" else [data] if name == "get_post" else []
        for p in found:
            known = self.posts.setdefault(p["post_id"], {})
            known.update({k: p[k] for k in ("post_id", "title", "author", "date", "tags", "url") if k in p})
            if "score" in p:
                known["score"] = p["score"]
        if name == "get_post" and data.get("post_id") not in self.opened:
            self.opened.append(data["post_id"])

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

    async def loop(self, instructions, user_input, tools, output_format=None):
        """LLM이 tool을 고르면 부르고 결과를 돌려주기를 반복해요. 최종 답변 텍스트를 돌려줘요.
        output_format이 있으면 최종 답을 그 JSON 형식으로 받아요."""
        extra = {"text": {"format": output_format}} if output_format else {}
        inputs = [{"role": "user", "content": user_input}]
        if self.failures:  # 서버에 못 붙었으면 LLM도 알게 해요
            inputs.append({"role": "developer", "content": "tool 서버에 연결하지 못했어요: "
                           + "; ".join(f["message"] for f in self.failures)})
        if not tools:
            return _respond(instructions=instructions, input=inputs, **extra).output_text.strip()

        for round_no in range(1, MAX_STEPS + 1):
            # 첫 번째는 tool을 꼭 하나 부르게 해요 (기록을 보지 않고 답하지 않게)
            res = _respond(instructions=instructions, input=inputs, tools=tools,
                           tool_choice="required" if round_no == 1 else "auto", **extra)
            calls = [item for item in res.output if item.type == "function_call"]
            if not calls:
                return res.output_text.strip()
            inputs += res.output
            for call in calls:
                output = await self.execute(round_no, call)
                inputs.append({"type": "function_call_output", "call_id": call.call_id, "output": output})

        self.hit_limit = True
        inputs.append({"role": "developer", "content": LIMIT_NOTE})
        return _respond(instructions=instructions, input=inputs, tools=tools, tool_choice="none",
                        **extra).output_text.strip()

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

    def draft_review(self, raw):
        """초안 점검의 JSON 답을 화면용으로 바꿔요. (답변 문장, 점검 결과). JSON이 아니면 (원문, None)."""
        data = mcp_client.parse_json(raw)
        if not isinstance(data, dict) or "summary" not in data:
            return raw, None
        tags, _ = posts_service.clean_tags([t for t in data.get("suggested_tags", []) if isinstance(t, str)][:posts_service.TAGS_MAX])
        comment_post = self.posts.get(data.get("comment_post_id", ""))
        return data["summary"], {
            "verdict": data.get("verdict", "unknown"),
            "verdict_label": DRAFT_VERDICTS.get(data.get("verdict"), DRAFT_VERDICTS["unknown"]),
            "recommendation": "comment" if comment_post and data.get("recommendation") == "comment" else "new_post",
            "comment_post": comment_post,
            # LLM이 고른 관련 글 중, 이번 실행에서 tool로 실제로 본 글만 (지어낸 id는 빼요)
            "related": [self.posts[i] for i in dict.fromkeys(data.get("related_post_ids", [])) if i in self.posts][:3],
            "suggested_title": data.get("suggested_title", "").strip()[:posts_service.TITLE_MAX],
            "suggested_tags": tags or [],
        }

    def cited_sources(self, answer):
        numbers = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
        return [s for s in self.sources if s["number"] in numbers]


def _dates(today=None):
    """지시문에 넣는 오늘, 이번 주, 지난주 (월요일~일요일). LLM이 날짜 계산을 틀리지 않게 미리 계산해 줘요."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    week = lambda start: f"{start.isoformat()}~{(start + timedelta(days=6)).isoformat()}"  # noqa: E731
    return {"today": today.isoformat(), "this_week": week(monday), "last_week": week(monday - timedelta(days=7))}


def _server_env(run_id, extra=None):
    """에이전트가 띄우는 감자밭 서버의 환경 변수.
    POTATO_MEMBER는 넘기지 않아요 (할 일 tool은 본인용). 근거 링크는 웹 화면에서 바로 열리게 상대 주소로 받아요.
    하위 프로세스는 셸의 환경 변수를 물려받지 않아서, 웹 앱과 같은 DB를 읽게 MONGO_URI, MONGO_DB를 넘겨요."""
    db_env = {name: os.environ[name] for name in ("MONGO_URI", "MONGO_DB") if os.environ.get(name)}
    return {**db_env, "POTATO_CALLER": "agent", "POTATO_RUN_ID": run_id, "POTATO_BASE_URL": "", **(extra or {})}


async def run_async(message, context=None, server_env=None):
    """요청 하나를 처리해요. 노트북에서는 await run_async(...)로, Flask에서는 run(...)으로 불러요.
    context: 화면이 함께 보내는 맥락 {"post_id": 보고 있는 글 id, "draft": {"title", "content"}} (둘 다 없어도 돼요)
    server_env: 감자밭 서버에 더 넘길 환경 변수 (노트북에서 서버 쪽 키만 비워 실패를 확인할 때 써요).
    키가 없거나 채팅 API가 실패하면 AgentError."""
    run_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    log_entry = {"source": "agent", "kind": "agent_run", "run_id": run_id, "message": message,
                 "context": _context_summary(context)}
    run = None
    try:
        kind = classify(message, context)
        rtype = REQUEST_TYPES[kind["type"]]
        run = _Run(run_id, kind["type"])
        log_entry.update(type=kind["type"], reason=kind["reason"])
        instructions = RUN_INSTRUCTIONS.format(**_dates(), label=rtype["label"],
                                               guide=rtype["guide"], not_found=NOT_FOUND)

        async with AsyncExitStack() as stack:
            tools = await run.connect(stack, server_env)
            answer = await run.loop(instructions, _user_input(message, context), tools, rtype.get("output"))

        review = None
        if kind["type"] == "draft_check":
            answer, review = run.draft_review(answer)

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
            "draft_review": review,
            "opened_posts": [run.posts[i] for i in run.opened if i in run.posts],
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


def run(message, context=None, server_env=None):
    return asyncio.run(run_async(message, context, server_env))


def _context_summary(context):
    """로그에는 초안 전문 대신 제목과 길이만 남겨요."""
    if not context:
        return None
    summary = {"post_id": context.get("post_id")} if context.get("post_id") else {}
    if context.get("draft"):
        summary["draft"] = {"title": context["draft"].get("title", ""), "length": len(context["draft"].get("content", ""))}
    return summary or None


def _write_log(entry):
    """로그를 못 남겨도 답은 그대로 돌려줘요."""
    try:
        tool_logs.add(entry)
    except Exception:  # noqa: BLE001
        log.exception("tool_logs에 에이전트 실행을 남기지 못했어요")
