"""독립 Agent 화면(#/agent): LLM이 생각→행동→판단 루프로 읽기 도구를 스스로 고르는 프로토타입(2026-12-16 사용자 결정).

매 단계 LLM이 JSON으로 {생각, 직전 관찰에 대한 판단, 행동(도구 1개 또는 final)}을 내고, 서버가 도구를 실행해 관찰 결과를
다음 단계 프롬프트에 넣는다. 도구(모두 읽기 전용, 같은 앱의 HTTP 계약): get_study_status(MCP), study_concept(id),
rag_brief(question). 도구 실행 최대 3회·LLM 호출 최대 4회·같은 도구·입력 재호출 금지, 형식 오류·알 수 없는 도구·잘못된
인자는 실행하지 않고 다음 판단에 실패로 넘긴다. 링크·출처는 이번 실행의 도구 결과에 나온 Notebook ID로만 서버가 만든다.
"""
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, jsonify, request

from .mcp_tools import LEVEL_LABEL, STATUS_LABEL, get_study_status
from .posts_validation import LIMITS, ValidationError, validate_question
from .rag_api import NOT_CONFIGURED

bp = Blueprint("agent", __name__, url_prefix="/api/agent")
log = logging.getLogger("board.agent")
MAX_TOOLS = 3
MAX_LLM = 4
MAX_ANSWER = 1500
MAX_LINKS = 3
OBSERVATION_CHARS = 6000  # 프롬프트에 넣는 관찰 데이터 한도(긴 제목 Notebook 20개 + 연결 수·구간 정도)
ID = re.compile(r"[0-9a-f]{24}")
# 답 본문의 원시 Notebook id: 괄호로 덧붙인 것은 지우고, 단독으로 쓴 것은 「제목」으로 바꾼다.
ID_IN_PARENS = re.compile(r"\s*[(\[]\s*(?:id\s*[:=]?\s*)?[0-9a-f]{24}\s*[)\]]", re.IGNORECASE)
ID_IN_TEXT = re.compile(r"(?:\bid\s*[:=]?\s*)?\b([0-9a-f]{24})\b", re.IGNORECASE)
RETRY_DELAYS = (1, 2)  # 일시 오류(503·429·timeout·연결)만 이 간격으로 최대 2번 다시 부른다. LLM 4회 한도와 별도
RUN_DEADLINE = 90  # 초: 재시도 대기가 이 실행 시간 상한을 넘기면 재시도하지 않는다
TRANSIENT_HTTP = {429, 500, 502, 503, 504}
ERROR_LABEL = {"http_503": "Gemini 서버 혼잡(503)", "http_429": "Gemini 요청 한도 초과(429)",
               "timeout": "응답 시간 초과", "connection": "연결 실패", "other": "알 수 없는 오류"}
SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{10,}|(?i:(?:api[_-]?key|key|token)=)\S+")
TOOLS = ("get_study_status", "study_concept", "rag_brief")

INSTRUCTION = """너는 개인 학습 노트 게시판의 학습 Agent다. 사용자의 요청을 보고, 아래 읽기 전용 도구를 한 번에 하나씩 골라 근거를 모은 뒤 답한다.

도구:
- get_study_status (input: {}) — 전체 Notebook의 학습 점수·상태·Page Flag(태그)별 평균과 Notebook별 graph_links(홈 그래프에서 직접 연결된 다른 Notebook 수). 학습 순서·무엇부터 공부할지 판단에 쓴다.
- study_concept (input: {"id": "<Notebook id>"}) — 한 Notebook의 구간별 이해도(아직 아님·미완료·부분 완료·이해 완료)와 점수. 복습 방법·약한 구간 판단에 쓴다. id는 이전 관찰에 나온 것만 쓸 수 있다.
- rag_brief (input: {"question": "<검색할 질문>"}) — Notebook 조각을 의미 검색해 노트 근거만으로 만든 1~2문장 안내와 출처 Notebook. 개념·내용 질문에 쓴다.

규칙:
- 매 응답은 JSON 객체 하나만 낸다. 형식: {"thought": "지금 무엇을 왜 할지", "judgment": "직전 관찰 결과가 충분한지·다음에 무엇이 필요한지(첫 단계는 빈 문자열)", "action": "get_study_status|study_concept|rag_brief|final", "input": {...}}
- 끝낼 때: {"thought": "...", "judgment": "...", "action": "final", "answer": "사용자에게 보일 답", "notebook_ids": ["관찰에 나온 id", ...]}
- 도구 실행은 최대 3회, 응답은 최대 4번이다. 같은 도구·같은 입력은 다시 부르지 않는다. 남은 횟수가 없으면 final로 답한다.
- 도구 실패나 거절도 관찰 결과다. 같은 것을 반복하지 말고 가진 근거로 판단한다.
- answer는 관찰 데이터에 있는 사실만 쓴다. 지어내지 않는다. 근거가 없으면 "근거 부족"이라고 밝히고 notebook_ids는 빈 배열로 둔다.
- answer는 장문 줄글 대신 줄마다 "- "로 시작하는 짧은 불렛 2~5개로 쓴다. 불렛 하나는 한 문장·한 행동이다.
- 개념·내용 질문의 answer는 핵심 불렛 2~3개로 짧게 하고, 자세한 내용은 Notebook에서 보게 한다.
- 학습 순서·공부 방법·무엇부터 공부할지 요청은 get_study_status 다음에 반드시 가장 먼저 권할 Notebook을 study_concept로 확인해 약한 구간 이름을 답에 넣는다(구간 확인 전에는 final로 끝내지 않는다). 내용 질문이 함께 있으면 남은 도구로 rag_brief도 쓴다.
- 무엇을 어떤 순서로 볼지는 학습 정도(점수·상태·약한 구간), 질문의 목적과 남은 시간(예: 면접 전날, 이번 주 안), 질문과의 관련성, 연결 정도(graph_links)를 함께 보고 질적으로 판단한다. 어느 하나를 공식처럼 가중하지 않는다. 목적·시간이 질문에 없으면 지어내지 않는다.
- graph_links는 본문 내용 유사도(임시 기준)로 계산한 AI 추천 연결선 수다. 다른 노트와 내용이 겹친다는 뜻일 뿐 중요도·면접 출제 가능성·선수 관계가 아니므로 그렇게 말하지 않는다. graph_status가 not_indexed·unavailable이면 0개가 아니라 연결 정보 없음이다.
- 학습 순서·공부 방법 요청의 answer는 불렛 3~5개로, 각 불렛에 「Notebook 제목」(필요하면 약한 구간 이름), 순서, 왜 그 순서인지(학습 정도·목적·관련성·연결)를 쓴다.
- 다시 읽기·덮고 설명하기·퀴즈 같은 범용 학습 팁과 "점수는 숙달 증명이 아니다" 안내는 화면이 따로 보여 준다. answer에 쓰지 않는다.
- answer에는 24자리 id를 쓰지 않는다. Notebook은 「제목」으로 부른다.
- notebook_ids에는 답의 근거이자 이동을 권할 Notebook을 관련 높은 순으로 최대 3개, 관찰 데이터에 나온 id만 넣는다. 첫 번째 id가 '바로 학습하러 가기' 버튼 하나가 되므로 가장 먼저 공부할 Notebook을 앞에 둔다. URL·링크는 쓰지 않는다.
- answer에는 불렛 "- " 외의 Markdown 기호(굵게·제목·링크·표)를 쓰지 않는다."""


class LocalClient:
    """MCP 읽기 도구의 HTTP 계약을 같은 앱 안에서 사용한다. 별도 DB/Chroma 핸들을 열지 않는다."""

    def __init__(self, app):
        self.app = app
        self.base = "local Flask app"

    def request(self, method, path, body=None):
        with self.app.test_client() as web:
            response = web.open(path, method=method, json=body)
            return response.status_code, response.get_json(silent=True)


def classify_llm_error(exc):
    """LLM 예외 → (오류 분류, 일시 오류 여부, HTTP 상태). google-genai APIError는 code를 가진다."""
    code = getattr(exc, "code", None)
    if isinstance(code, int) and 100 <= code < 600:
        return f"http_{code}", code in TRANSIENT_HTTP, code
    name = type(exc).__name__
    if isinstance(exc, TimeoutError) or "Timeout" in name:
        return "timeout", True, None
    if isinstance(exc, ConnectionError) or "Connect" in name or "Network" in name:
        return "connection", True, None
    return "other", False, None


def _error_label(kind, status):
    if kind in ERROR_LABEL:
        return ERROR_LABEL[kind]
    return f"Gemini 서버 오류({status})" if status and status >= 500 else f"Gemini 요청 거부({status})"


def _short_message(exc):
    """로그용 짧은 오류 메시지: 키처럼 보이는 값을 지우고 200자로 자른다."""
    text = str(getattr(exc, "message", None) or exc)
    return re.sub(r"\s+", " ", SECRET.sub("[redacted]", text)).strip()[:200]


class Rejected(Exception):
    """LLM이 고른 행동을 실행하지 않는다(형식 오류·알 수 없는 도구·잘못된 인자·중복·한도)."""


def _decode(raw):
    """LLM 응답 JSON 객체. ```json 블록으로 감싼 응답만 벗긴다."""
    fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", raw.strip(), re.IGNORECASE | re.DOTALL)
    try:
        data = json.loads(fenced.group(1) if fenced else raw)
    except ValueError:
        raise Rejected("형식 오류: JSON 객체 하나만 내야 합니다.") from None
    if not isinstance(data, dict) or not isinstance(data.get("thought"), str) or not isinstance(data.get("action"), str) \
            or not isinstance(data.get("judgment", ""), str):
        raise Rejected("형식 오류: thought·judgment·action 문자열이 필요합니다.")
    if data["action"] == "final":
        answer, ids = data.get("answer"), data.get("notebook_ids", [])
        if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_ANSWER:
            raise Rejected(f"형식 오류: final의 answer는 비어 있지 않은 {MAX_ANSWER}자 이하 문자열이어야 합니다.")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise Rejected("형식 오류: notebook_ids는 문자열 배열이어야 합니다.")
    elif not isinstance(data.get("input", {}), dict):
        raise Rejected("형식 오류: input은 JSON 객체여야 합니다.")
    return data


def _http(result):
    """(상태, JSON) → (JSON, 오류 메시지)."""
    status, data = result
    if status == 200 and isinstance(data, dict):
        return data, None
    message = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
    return None, message if isinstance(message, str) and message else f"HTTP {status}"


class _Run:
    def __init__(self, question, client, chat, log_call=None, sleep=time.sleep, clock=time.monotonic, model=None,
                 retry_delays=RETRY_DELAYS):
        self.question, self.client, self.chat = question, client, chat
        self.run_id, self.model, self.log_call = uuid.uuid4().hex, model, log_call
        self.sleep, self.clock, self.retry_delays = sleep, clock, tuple(retry_delays)
        self.started = clock()
        self.steps, self.errors, self.seen, self.tools = [], [], set(), []
        self.notebooks = {}  # 이번 실행의 도구 결과에 나온 Notebook: id → {"title", "page"(rag 출처면 True)}

    # --- 도구 ---

    def _see(self, id, title, page=False):
        if isinstance(id, str) and ID.fullmatch(id) and isinstance(title, str):
            known = self.notebooks.setdefault(id, {"title": title, "page": False})
            known["page"] = known["page"] or page

    def check(self, tool, args):
        if tool not in TOOLS:
            raise Rejected(f"알 수 없는 도구입니다: {tool[:40]}. get_study_status·study_concept·rag_brief만 쓸 수 있습니다.")
        if tool == "get_study_status" and args:
            raise Rejected("인자가 올바르지 않습니다: get_study_status는 input {}만 받습니다.")
        if tool == "study_concept":
            if set(args) != {"id"} or not isinstance(args["id"], str) or not ID.fullmatch(args["id"]):
                raise Rejected("인자가 올바르지 않습니다: study_concept는 input {\"id\": 24자리 Notebook id}만 받습니다.")
            if args["id"] not in self.notebooks:
                raise Rejected("이번 실행의 도구 결과에 나온 Notebook id만 쓸 수 있습니다. 먼저 get_study_status나 rag_brief로 찾으세요.")
        if tool == "rag_brief" and (set(args) != {"question"} or not isinstance(args["question"], str)
                                    or not args["question"].strip() or len(args["question"]) > LIMITS["question"]):
            raise Rejected(f"인자가 올바르지 않습니다: rag_brief는 input {{\"question\": 1~{LIMITS['question']}자 문자열}}만 받습니다.")
        key = (tool, json.dumps(args, sort_keys=True, ensure_ascii=False))
        if key in self.seen:
            raise Rejected("같은 도구·같은 입력은 다시 실행하지 않습니다. 이미 받은 관찰 결과로 판단하세요.")
        if len(self.tools) >= MAX_TOOLS:
            raise Rejected(f"도구 실행 한도({MAX_TOOLS}회)에 도달했습니다. final로 답하세요.")
        self.seen.add(key)

    def execute(self, tool, args):
        """(관찰 데이터, 요약, 오류). 실패해도 재시도하지 않는다."""
        self.tools.append(tool)
        try:
            if tool == "get_study_status":
                data = get_study_status(self.client)
                if data.get("ok") is False:
                    return None, None, (data.get("error") or {}).get("message", "도구 실행에 실패했습니다.")
                return self._status(data)
            if tool == "study_concept":
                data, error = _http(self.client.request("GET", f"/api/study/concepts/{args['id']}"))
                return (None, None, error) if error else self._concept(args["id"], data)
            data, error = _http(self.client.request("POST", "/api/rag/brief", {"question": args["question"].strip()}))
            return (None, None, error) if error else self._brief(data)
        except Exception:
            log.exception("tool=%s status=error", tool)
            return None, None, "도구 연결 또는 처리에 실패했습니다."

    def _status(self, data):
        notes = data.get("notebooks") or []
        for n in notes:
            self._see(n.get("id"), n.get("title"))
        obs = {"overall": data.get("overall"),
               "page_flags": [{"label": f.get("label"), "average_score": f.get("average_score"), "notebooks": f.get("notebooks")}
                              for f in (data.get("page_flags") or [])[:10]],
               "graph": data.get("graph"),
               "notebooks_by_priority": [{"id": n["id"], "title": n["title"], "page_flags": n.get("page_flags"),
                                          "score": round(n.get("score", 0)), "status": n.get("status_label"),
                                          "updated_after_check": n.get("updated_after_check"),
                                          "graph_links": n.get("graph_links"), "graph_status": n.get("graph_status")}
                                         for n in notes[:20]]}
        first = notes[0] if notes else None
        summary = f"Notebook {len(notes)}개 · Page Flag {len(obs['page_flags'])}개" + (
            f" · 우선 「{first['title']}」({round(first.get('score', 0))}점, {first.get('status_label')})" if first else "")
        return obs, summary, None

    def _concept(self, id, data):
        row = data.get("concept") or {}
        title = row.get("title") or self.notebooks[id]["title"]
        sections = [{"title": s.get("title"), "level": LEVEL_LABEL.get(s.get("level"), s.get("level")),
                     "score": round(s.get("score", 0)), "answered": s.get("answered")}
                    for s in data.get("sections") or [] if isinstance(s, dict)]
        weak = sorted((s for s in sections if s["level"] != LEVEL_LABEL["understood"]), key=lambda s: s["score"])
        obs = {"id": id, "title": title, "score": round(row.get("score", 0)),
               "status": STATUS_LABEL.get(row.get("status"), row.get("status")),
               "updated_after_check": row.get("updated_after_check"), "sections": sections}
        summary = f"「{title}」 구간 {len(sections)}개 · 이해 완료 아닌 구간 {len(weak)}개" + (
            f"(가장 약함: {weak[0]['title']} {weak[0]['level']} {weak[0]['score']}점)" if weak else "")
        return obs, summary, None

    def _brief(self, data):
        sources = [s for s in data.get("sources") or [] if isinstance(s, dict)]
        grounded = data.get("grounded") is True and isinstance(data.get("answer"), str) and bool(data["answer"].strip())
        if grounded:
            for s in sources:
                self._see(s.get("id"), s.get("title"), page=True)
        obs = {"grounded": grounded, "answer": data.get("answer") if grounded else "",
               "sources": [{"id": s.get("id"), "title": s.get("title"), "section": s.get("section")} for s in sources]
               if grounded else []}
        top = obs["sources"][0] if obs["sources"] else None
        summary = (f"근거 있음: 「{top['title']}」" + (f"의 「{top['section']}」 구역" if top.get("section") else "")
                   + f" — {obs['answer']}") if grounded and top else "근거 없음: 관련 Notebook 조각을 찾지 못했습니다."
        return obs, summary, None

    # --- 루프 ---

    def prompt(self, calls):
        lines = [f"사용자 요청: {self.question}", "", "지금까지의 단계:" if self.steps else "아직 실행한 단계가 없다."]
        for s in self.steps:
            lines += [f"[{s['n']}단계] 생각: {s['thought']}", f"행동: {s['action']} {json.dumps(s['input'], ensure_ascii=False)}",
                      f"결과 상태: {s['status']}", f"관찰 요약: {s['observation']}"]
            if s.get("data") is not None:
                lines.append("관찰 데이터: " + json.dumps(s["data"], ensure_ascii=False)[:OBSERVATION_CHARS])
        left_llm = MAX_LLM - calls
        lines += ["", f"남은 도구 실행 {MAX_TOOLS - len(self.tools)}회, 남은 응답 {left_llm}번."
                  + (" 이번이 마지막 응답이다. 반드시 action final로 답하라." if left_llm == 1 else ""),
                  "다음 응답(JSON 객체 하나):"]
        return "\n".join(lines)

    def run(self):
        for calls in range(MAX_LLM):
            got = self.generate(calls + 1, self.prompt(calls))
            if got is None:
                return self.finish(None, "llm_error")
            raw, attempt, ms = got
            n = len(self.steps) + 1
            try:
                data = _decode(raw or "")
                self.record(calls + 1, attempt, ms)
            except Rejected as e:
                self.record(calls + 1, attempt, ms, error_type="invalid_json" if (raw or "").strip() else "empty")
                self.steps.append({"n": n, "thought": "", "judgment": "", "action": "(형식 오류)", "input": {},
                                   "status": "rejected", "observation": str(e)})
                continue
            if self.steps and data.get("judgment"):
                self.steps[-1]["judgment"] = data["judgment"].strip()
            if data["action"] == "final":
                return self.finish(data, "final")
            tool, args = data["action"], data.get("input", {})
            step = {"n": n, "thought": data["thought"].strip(), "judgment": "", "action": tool[:40], "input": args}
            self.steps.append(step)
            try:
                self.check(tool, args)
            except Rejected as e:
                step.update(status="rejected", observation=str(e))
                continue
            obs, summary, error = self.execute(tool, args)
            if error:
                self.errors.append({"tool": tool, "message": error})
                step.update(status="error", observation=f"실패: {error}")
            else:
                step.update(status="ok", observation=summary, data=obs)
            log.info("tool=%s status=%s step=%d", tool, step["status"], n)
        return self.finish(None, "llm_limit")

    # --- LLM 호출·기록 ---

    def record(self, step, attempt, ms, error_type=None, status=None, exc=None):
        """LLM 호출 시도 1건 기록. 질문·프롬프트·노트·답 본문은 넣지 않는다. 저장 실패는 응답을 깨지 않는다."""
        if self.log_call is None:
            return
        doc = {"at": datetime.now(timezone.utc), "run_id": self.run_id, "step": step, "attempt": attempt, "model": self.model,
               "result": "error" if error_type else "ok", "error_type": error_type, "http_status": status,
               "error_class": type(exc).__name__ if exc else None, "error_message": _short_message(exc) if exc else None,
               "duration_ms": ms}
        try:
            self.log_call(doc)
        except Exception:
            log.exception("agent llm call log write failed")

    def generate(self, step, prompt):
        """(응답, 시도 번호, ms) 또는 최종 실패 None. 일시 오류만 짧게 기다려 다시 부르고, 실행 시간 상한은 넘지 않는다."""
        for attempt in range(1, len(self.retry_delays) + 2):
            began = self.clock()
            try:
                raw = self.chat.generate(INSTRUCTION, prompt)
                return raw, attempt, int((self.clock() - began) * 1000)
            except Exception as exc:
                ms = int((self.clock() - began) * 1000)
                kind, transient, status = classify_llm_error(exc)
                log.warning("agent llm error run=%s step=%d attempt=%d type=%s class=%s", self.run_id, step, attempt, kind,
                            type(exc).__name__)
                self.record(step, attempt, ms, kind, status, exc)
                delay = self.retry_delays[attempt - 1] if attempt <= len(self.retry_delays) else None
                if transient and delay is not None and self.clock() - self.started + delay < RUN_DEADLINE:
                    self.sleep(delay)
                    continue
                self.errors.append({"tool": "llm", "message": f"AI 응답을 받지 못했습니다: {_error_label(kind, status)}."
                                                              " 잠시 후 다시 시도해 주세요."})
                return None

    def _hide_ids(self, text):
        text = ID_IN_PARENS.sub("", text)
        return ID_IN_TEXT.sub(lambda m: f"「{self.notebooks[m[1]]['title']}」" if m[1] in self.notebooks else "Notebook", text)

    def finish(self, data, stopped):
        dropped = 0
        if data:
            wanted = list(dict.fromkeys(data.get("notebook_ids") or []))
            ids = [i for i in wanted if i in self.notebooks][:MAX_LINKS]
            dropped = len([i for i in wanted if i not in self.notebooks])
            answer = self._hide_ids(data["answer"].strip())
            self.steps.append({"n": len(self.steps) + 1, "thought": data["thought"].strip(), "judgment": "", "action": "final",
                               "input": {}, "status": "final",
                               "observation": "최종 답변" + (f" · 관찰에 없는 Notebook id {dropped}개 제외" if dropped else "")})
        else:
            # 최종 답을 받지 못함: 지금까지 관찰한 근거(근거 있는 rag 안내, 살펴본 Notebook)만 보여 준다.
            briefs = [s["data"]["answer"] for s in self.steps if s.get("status") == "ok" and s["action"] == "rag_brief"
                      and s["data"]["grounded"]]
            looked = [s["data"]["id"] for s in self.steps if s.get("status") == "ok" and s["action"] == "study_concept"]
            pages = [i for i, v in self.notebooks.items() if v["page"]]
            ids = list(dict.fromkeys(pages + looked + list(self.notebooks)[:MAX_LINKS]))[:MAX_LINKS]
            reason = "단계 한도(AI 응답 4번)에 도달해" if stopped == "llm_limit" else "AI 응답을 받지 못해"
            answer = f"{reason} 지금까지의 도구 결과로 마무리합니다." + (f"\n{briefs[-1]}" if briefs else "")
        sources = [{"id": i, "title": self.notebooks[i]["title"]} for i in ids]
        # 이동 행동은 가장 관련 높은(첫) Notebook 하나뿐이다. 나머지는 sources(답변 근거)로만 남는다.
        actions = [{"label": f"Notebook 바로 읽으러 가기: 「{s['title']}」" if self.notebooks[s["id"]]["page"]
                    else f"바로 학습하러 가기: 「{s['title']}」",
                    "href": f"#/posts/{s['id']}" if self.notebooks[s["id"]]["page"] else f"#/assistant/concepts/{s['id']}",
                    "primary": True} for s in sources[:1]]
        steps = [{k: v for k, v in s.items() if k != "data"} for s in self.steps]
        return {"run_id": self.run_id, "answer": answer, "grounded": bool(sources), "actions": actions, "sources": sources, "steps": steps,
                "tools": list(self.tools), "errors": self.errors, "stopped": stopped,
                "log": [{"tool": s["action"], "status": s["status"]} for s in steps]}


def run_agent(question, client, chat, **options):
    return _Run(question, client, chat, **options).run()


@bp.post("/run")
def run():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"question"}:
        abort(400, description="질문만 JSON 객체로 보내 주세요.")
    try:
        question = validate_question(data)
    except ValidationError as e:
        abort(400, description=str(e))
    chat = current_app.extensions.get("agent_chat")
    if chat is None:
        abort(503, description=NOT_CONFIGURED)
    calls = current_app.extensions["mongo_client"][current_app.config["MONGO_DB_NAME"]]["agent_llm_calls"]
    result = run_agent(question, LocalClient(current_app._get_current_object()), chat, log_call=calls.insert_one,
                       model=current_app.config.get("RAG_CHAT_MODEL"),
                       retry_delays=current_app.config.get("AGENT_RETRY_DELAYS", RETRY_DELAYS))
    path = current_app.config.get("AGENT_LOG_PATH") or os.path.join(current_app.instance_path, "agent-runs.jsonl")
    record = {"at": datetime.now(timezone.utc).isoformat(), "run_id": result["run_id"], "stopped": result["stopped"], "steps": result["log"]}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # O_APPEND: 여러 요청의 JSONL 기록이 덮어써지지 않는다. 질문·생각·답·관찰 내용은 저장하지 않는다.
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except OSError:
        current_app.logger.exception("Agent 실행 로그 저장 실패")
        abort(503, description="Agent 실행 로그를 저장하지 못했습니다. 결과를 확인할 수 없습니다.")
    return jsonify(result)
