"""Agent 3단계 (2/3): 웹에서 Agent를 쓰기 위한 포장. POST /api/agent/run 이 이걸 부릅니다.

하는 일
1. 요청 검사: chat이면 질문, check_draft("AI로 점검")면 초안 제목·본문
2. 분당 실행 수 제한: 실행 1번 = Gemini 2~5번이라 무료 한도를 빨리 씀
3. MCP 서버에 연결 → tool 목록 + 로컬 tool(ask_board, reply_out_of_scope) → runner 실행
4. 대화 기록 저장 (chat만)

MCP 연결은 요청마다 새로 엽니다. Flask는 동기, mcp.Client는 비동기라 anyio.run으로 한 요청 안에서 열고 닫습니다.
(연결을 계속 들고 있으려면 별도 스레드·이벤트 루프 관리가 필요해서, 학습용으로는 단순한 쪽을 골랐습니다.)
"""
import os
import re
import threading
import time
from collections import deque
from typing import Any, Callable

import anyio
from mcp import Client

from agent.history import ConversationStore
from agent.llm import AgentLLM
from agent.run_log import AgentRunLogger
from agent.runner import AgentRequest, run_agent
from agent.tools import ASK_BOARD, REPLY_OUT_OF_SCOPE, LocalToolError, Toolbox

DEFAULT_MCP_URL = "http://mcp:8000/mcp"
CHECK_DRAFT_QUESTION = "이 초안을 새 글로 올려도 될까요? 중복, 제목, 태그를 점검해 주세요."
MAX_QUESTION_CHARS = 500


class AgentInputError(ValueError):
    """요청 형식이 틀림 → 400"""


class AgentRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"AI 도우미 요청이 너무 많습니다. 약 {retry_after}초 뒤에 다시 시도해 주세요.")
        self.retry_after = retry_after


def mcp_url() -> str:
    return os.getenv("AGENT_MCP_URL") or DEFAULT_MCP_URL          # .env에 빈 값으로 있어도 기본값


class AgentService:
    def __init__(self, llm: AgentLLM, rag_ask: Callable[[str], dict] | None, mcp_target: Any = None,
                 store: ConversationStore | None = None, run_logger: AgentRunLogger | None = None,
                 limit_per_min: int | None = None, post_dates: Callable[[list[int]], dict] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        """mcp_target: MCP 서버 주소(문자열) 또는 서버 객체(테스트: 네트워크 없이 연결).
        rag_ask: 질문 → RAG 응답 dict (RagService.ask). 오류는 rag/service.py의 예외 그대로."""
        self.llm, self.rag_ask = llm, rag_ask
        self.mcp_target = mcp_target or mcp_url()
        self.store = store or ConversationStore()
        self.run_logger = run_logger or AgentRunLogger()
        self.limit = int(os.getenv("AGENT_RATE_LIMIT_PER_MIN") or 6) if limit_per_min is None else limit_per_min
        self.post_dates = post_dates or _post_dates_from_db
        self._clock = clock
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    # ---------- 1. 요청 검사 ----------
    @staticmethod
    def parse(payload: dict) -> tuple[AgentRequest, str | None]:
        if not isinstance(payload, dict):
            raise AgentInputError("요청 본문은 JSON 객체여야 합니다.")
        mode = payload.get("mode") or "chat"
        if mode not in ("chat", "check_draft"):
            raise AgentInputError('mode는 "chat" 또는 "check_draft"여야 합니다.')
        session_id = payload.get("session_id")
        if session_id is not None and (not isinstance(session_id, str) or len(session_id) > 64):
            raise AgentInputError("session_id는 64자 이하 문자열이어야 합니다.")
        post_id = payload.get("post_id")
        if post_id is not None and (not isinstance(post_id, int) or isinstance(post_id, bool) or post_id < 1):
            raise AgentInputError("post_id는 1 이상의 정수여야 합니다.")

        if mode == "check_draft":
            draft = payload.get("draft")
            if not isinstance(draft, dict):
                raise AgentInputError('check_draft에는 "draft": {"title", "body"}가 필요합니다.')
            title, body = (draft.get("title") or "").strip(), (draft.get("body") or "").strip()
            if len(title) < 2 or len(body) < 10:
                raise AgentInputError("점검하려면 제목(2자 이상)과 본문(10자 이상)을 먼저 입력해 주세요.")
            if len(title) > 200 or len(body) > 5000:
                raise AgentInputError("제목은 200자, 본문은 5000자까지 점검할 수 있습니다.")
            question = (payload.get("question") or CHECK_DRAFT_QUESTION).strip()[:MAX_QUESTION_CHARS]
            return AgentRequest(question, "check_draft", draft={"title": title, "body": body}), None

        question = payload.get("question")
        if not isinstance(question, str) or not question.strip():
            raise AgentInputError('요청 본문에 문자열 "question"이 필요합니다.')
        if len(question) > MAX_QUESTION_CHARS:
            raise AgentInputError(f"질문은 {MAX_QUESTION_CHARS}자까지 입력할 수 있습니다.")
        return AgentRequest(question.strip(), "chat", post_id=post_id), session_id

    # ---------- 2. 분당 제한 ----------
    def _take(self) -> None:
        with self._lock:
            now = self._clock()
            while self._calls and now - self._calls[0] >= 60:
                self._calls.popleft()
            if self.limit and len(self._calls) >= self.limit:
                raise AgentRateLimited(max(1, int(60 - (now - self._calls[0])) + 1))
            self._calls.append(now)

    # ---------- 3. 실행 ----------
    def run(self, payload: dict) -> dict:
        req, session_id = self.parse(payload)
        self._take()
        if req.mode == "chat":
            req.history = self.store.get(session_id)
        result = anyio.run(self._run, req)
        # 중복 후보처럼 작성일이 없는 참고 글에 DB의 작성일을 채움 (과거 글이라는 걸 화면에 보이려고)
        missing = [p["id"] for p in result["posts"] if not p.get("created_at")]
        if missing:
            dates = self.post_dates(missing)
            for p in result["posts"]:
                p["created_at"] = p.get("created_at") or dates.get(p["id"])
        if req.mode == "chat" and result["status"] == "ok":
            self.store.add(session_id, req.question, result["answer"])     # 4. 대화 기록 (멈춘 실행은 넣지 않음)
        return result

    async def _run(self, req: AgentRequest) -> dict:
        connected = False
        try:
            async with Client(self.mcp_target) as client:
                toolbox = await Toolbox(client, local={"ask_board": self._ask_board}).load([ASK_BOARD, REPLY_OUT_OF_SCOPE])
                connected = True
                return await run_agent(req, self.llm, toolbox, self.run_logger)
        except Exception:
            # 연결 전 실패 = MCP 서버 꺼짐. 연결 후 tool 오류는 runner가 이미 결과로 처리하므로 여기 오지 않음
            if not connected:
                raise AgentUnavailable("tool 서버(MCP)에 연결할 수 없습니다. mcp 컨테이너가 켜져 있는지 확인해 주세요.") from None
            raise

    # ---------- 로컬 tool: ask_board (결정 8) ----------
    async def _ask_board(self, args: dict) -> dict:
        from rag.embedding import UpstreamError
        from rag.index import IndexMismatchError
        from rag.retrieve import IndexEmptyError, QuestionError
        from rag.service import NotConfigured, RateLimited

        question = args.get("question")
        if not isinstance(question, str) or not question.strip():
            raise LocalToolError("invalid_input", "question(문자열)이 필요합니다.")
        if self.rag_ask is None:
            raise LocalToolError("upstream_unavailable", "게시판 검색(RAG)이 설정되지 않았습니다.")
        try:
            # RagService.ask는 동기 함수(임베딩 + Gemini 호출)라 스레드에서 실행
            res = await anyio.to_thread.run_sync(self.rag_ask, question)
        except QuestionError as e:
            raise LocalToolError("invalid_input", str(e)) from None
        except RateLimited as e:
            raise LocalToolError("rate_limited", str(e)) from None
        except (IndexEmptyError, IndexMismatchError, NotConfigured) as e:
            raise LocalToolError("upstream_unavailable", f"게시판 검색 색인을 쓸 수 없습니다: {e}") from None
        except UpstreamError as e:
            code = "rate_limited" if e.code == 429 else "upstream_unavailable"
            raise LocalToolError(code, "게시판 검색(Gemini) 호출에 실패했습니다.") from None
        # RAG 답은 과거 글 기준 → 출처마다 작성일을 붙여서 Agent가 날짜와 함께 말하게 함
        sources = res.get("sources", [])
        dates = self.post_dates([s["post_id"] for s in sources])
        # RAG 답의 근거 번호 [1]을 글 ID [#12]로 바꿈. 그대로 두면 Agent가 [#1]처럼 번호를 글 ID로 착각함 (실제 실행에서 발견)
        num_to_id = {s.get("number"): s["post_id"] for s in sources}
        answer = re.sub(r"\[(\d+)\]", lambda m: f"[#{num_to_id[int(m.group(1))]}]" if int(m.group(1)) in num_to_id else "",
                        res.get("answer") or "")
        return {
            "answer": answer,
            "insufficient_evidence": res.get("insufficient_evidence"),
            "sources": [{"number": s.get("number"), "post_id": s["post_id"], "title": s.get("title"),
                         "created_at": dates.get(s["post_id"])} for s in res.get("sources", [])],
        }


class AgentUnavailable(Exception):
    """Agent를 실행할 수 없는 서버 상태 (MCP 서버 꺼짐, 키 없음) → 503"""


def _post_dates_from_db(ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    from sqlalchemy import select

    from db.models import Post
    from db.session import SessionLocal
    with SessionLocal() as s:
        rows = s.execute(select(Post.id, Post.created_at).where(Post.id.in_(ids))).all()
    return {i: c.isoformat(timespec="minutes") for i, c in rows}
