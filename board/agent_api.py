"""독립 Agent 화면의 읽기 전용 실행. Flask 내부 HTTP 경로와 MCP 읽기 도구의 같은 계약을 사용한다."""
import json
import logging
import os
import re
from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, jsonify, request

from .mcp_tools import get_study_status, search_notes
from .posts_validation import ValidationError, validate_question

bp = Blueprint("agent", __name__, url_prefix="/api/agent")
log = logging.getLogger("board.agent")
TYPES = {"order", "method", "question", "duplicate", "writing"}
MAX_STEPS = 3
ID = re.compile(r"[0-9a-f]{24}")


class LocalClient:
    """MCP 읽기 도구의 HTTP 계약을 같은 앱 안에서 사용한다. 별도 DB/Chroma 핸들을 열지 않는다."""

    def __init__(self, app):
        self.app = app
        self.base = "local Flask app"

    def request(self, method, path, body=None):
        with self.app.test_client() as web:
            response = web.open(path, method=method, json=body)
            return response.status_code, response.get_json(silent=True)


def classify(question):
    """단어 하나가 아니라 요청 동작 구절로 판정한다. 학습 요청을 글쓰기·중복보다 먼저 본다("공부 계획을 작성해줘"는 순서)."""
    rules = (("order", ("순서", "공부 계획", "학습 계획", "먼저 공부")),
             ("method", ("복습", "공부 방법", "어떻게 공부")),
             ("duplicate", ("중복 글", "중복인지", "중복 확인", "올려도", "비슷한 글")),
             ("writing", ("제목", "Page Flag", "글쓰기", "초안")))
    return next((kind for kind, phrases in rules if any(p in question for p in phrases)), "question")


def match_page_flag(question, flags):
    """질문에 독립된 이름으로 나온 Page Flag(대소문자 무시). 앞뒤가 라틴 글자·숫자면 다른 단어의 일부라 제외하고
    ('iOS' 속 'OS'), 여러 개가 맞으면 가장 긴 이름을 고른다. 한글 조사('OS와')는 경계로 본다."""
    names = [f["name"] for f in flags if f.get("name")]
    hits = [n for n in names
            if re.search(r"(?<![A-Za-z0-9])" + re.escape(n.casefold()) + r"(?![A-Za-z0-9])", question.casefold())]
    return max(hits, key=len, default=None)


def run_agent(question, kind, client, notebook_id=None):
    """한 요청에 최대 3회, 동일 도구·입력 재호출 없음. 실패는 최종 답에 드러내고 재시도하지 않는다."""
    kind = classify(question) if kind == "auto" else kind
    if kind not in TYPES or notebook_id is not None and (not isinstance(notebook_id, str) or not ID.fullmatch(notebook_id)):
        raise ValueError("요청 유형 또는 Notebook ID가 올바르지 않습니다.")
    steps, seen, errors, sources = [], set(), [], []

    def call(name, arguments, execute):
        key = (name, repr(arguments))
        if len(steps) >= MAX_STEPS or key in seen:
            raise RuntimeError("Agent 단계 제한 또는 중복 도구 호출")
        seen.add(key)
        try:
            data = execute()
            if isinstance(data, dict) and data.get("ok") is False:
                message = data.get("error", {}).get("message", "도구 실행에 실패했습니다.")
            elif isinstance(data, tuple):
                status, payload = data
                message = (payload.get("error", {}).get("message") if isinstance(payload, dict) else None) or f"HTTP {status}" if status != 200 else None
                data = payload
            else:
                message = None
            if not isinstance(data, dict) or message:
                message = message or "도구 응답 형식이 올바르지 않습니다."
        except Exception:
            log.exception("tool=%s status=error", name)
            data, message = None, "도구 연결 또는 처리에 실패했습니다."
        # 복합 도구가 ok=True 안에 넣은 부분 실패(get_study_status의 요약)는 결과를 쓰되 partial로 남긴다.
        nested = data.get("notebook") if not message and isinstance(data, dict) else None
        summary = nested.get("summary") if isinstance(nested, dict) else None
        partial = (summary.get("error") or {}).get("message", "요약을 만들지 못했습니다.") \
            if isinstance(summary, dict) and summary.get("available") is False else None
        failure = message or partial
        steps.append({"tool": name, "status": "error" if message else "partial" if partial else "ok",
                      **({"error": failure} if failure else {})})
        log.info("tool=%s status=%s step=%d", name, steps[-1]["status"], len(steps))
        if failure:
            errors.append({"tool": name, "message": failure})
        return data if not message else None

    answer = ""
    if kind == "question":
        data = call("rag_ask", {"question": question}, lambda: client.request("POST", "/api/rag/ask", {"question": question}))
        if data:
            sources = data.get("sources", [])
            answer = data.get("answer", "")
            if not data.get("grounded"):
                answer += "\nNotebook 근거가 부족합니다."
    elif kind in ("order", "method"):
        status = call("get_study_status", {"notebook_id": notebook_id if kind == "method" else None},
                      lambda: get_study_status(client, notebook_id if kind == "method" else None))
        if status:
            if kind == "order":
                # 기존 MCP 결과의 우선순위(낮은 점수·복습 상태)를 유지한다. 주제는 질문에 이름이 든 실제 Page Flag다.
                notes = status.get("notebooks", [])
                flag = match_page_flag(question, status.get("page_flags", []))
                selected, scope = notes, "전체 Notebook (질문에 맞는 Page Flag 없음)"
                if flag:
                    found = call("search_notes", {"page_flags": [flag]}, lambda: search_notes(client, page_flags=[flag]))
                    # 검색 실패면 범위를 알 수 없으므로 '없음'이라 하지 않고 실패만 알린다(아래 errors).
                    ids = {n["id"] for n in found.get("notebooks", [])} if found else None
                    selected, scope = [n for n in notes if ids is not None and n["id"] in ids], f"{flag} Page Flag"
                if selected:
                    sources = [{"id": n["id"], "title": n["title"]} for n in selected[:5]]
                    answer = f"{scope} 학습 순서: " + " → ".join(
                        f"{n['title']} ({n['status_label']}, {round(n['score'])}점)" for n in selected[:5])
                    answer += "\n점수는 퀴즈 확인 기록이며 숙달 증명이 아닙니다. 개념 상세에서 구간별 질문으로 확인하세요."
                elif not errors:
                    answer = f"{scope}에서 Notebook을 찾지 못했습니다."
            else:
                detail = status.get("notebook")
                if detail:
                    weak = [s["title"] for s in detail["sections"] if s["level"] != "understood"]
                    sources = [{"id": detail["id"], "title": detail["title"]}]
                    answer = (f"{detail['title']}: " + (", ".join(weak) if weak else "다시 확인할 구간 없음")
                              + ". Notebook을 덮고 먼저 설명한 뒤 구간별 퀴즈로 확인해 보세요. "
                              + f"#/assistant/concepts/{detail['id']} — 점수는 숙달 증명이 아닙니다.")
                else:
                    answer = "복습할 Notebook을 선택하면 약한 구간을 안내할 수 있습니다. 학습 가이드에서 Notebook을 골라 주세요."
    else:
        semantic = call("rag_search", {"question": question}, lambda: client.request("POST", "/api/rag/search", {"question": question}))
        if semantic:
            sources = semantic.get("results", [])[:5]
            keyword = question[:100]
            found = call("search_notes", {"keyword": keyword}, lambda: search_notes(client, keyword=keyword))
            if found:
                ids = {s["id"] for s in sources}
                sources += [{"id": n["id"], "title": n["title"]} for n in found.get("notebooks", []) if n["id"] not in ids][:5]
                if kind == "duplicate":
                    answer = ("관련 Notebook을 검토해 주세요. 내용이 겹치는지 직접 확인한 뒤 새 Notebook 또는 기존 글의 Sticky Memo를 선택하세요."
                              if sources else "검색된 Notebook이 없습니다. 색인 밖의 글까지 중복이 없다고 단정할 수 없습니다.")
                else:
                    suggested = call("editor_suggest", {"body": question},
                                     lambda: client.request("POST", "/api/editor/suggest", {"title": "", "body": question}))
                    if suggested:
                        flags = suggested.get("tags", [])
                        answer = (f"추천 제목: {suggested.get('title', '')} · 추천 Page Flags: {', '.join(flags) if flags else '없음'}. "
                                  "내용 점검 제안은 저장 전 작성 화면에서 직접 검토하세요. ")
                    else:
                        answer = "제목·Page Flags 추천을 만들지 못했습니다. "
                    answer += ("관련 Notebook을 먼저 비교하고 새 Notebook 또는 Sticky Memo 중 직접 선택하세요. "
                               "이 화면은 저장하지 않습니다.")
    if errors:
        answer = (answer + "\n" if answer else "") + "실패: " + "; ".join(f"{e['tool']}: {e['message']}" for e in errors)
    return {"type": kind, "answer": answer, "sources": sources, "tools": [s["tool"] for s in steps],
            "log": steps, "errors": errors}


@bp.post("/run")
def run():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - {"question", "type", "notebook_id"}:
        abort(400, description="질문과 요청 유형을 JSON 객체로 보내 주세요.")
    try:
        question = validate_question({"question": data.get("question")})
        kind = data.get("type", "auto")
        if not isinstance(kind, str):
            raise ValueError("요청 유형이 올바르지 않습니다.")
        result = run_agent(question, kind, LocalClient(current_app._get_current_object()), data.get("notebook_id"))
        path = current_app.config.get("AGENT_LOG_PATH") or os.path.join(current_app.instance_path, "agent-runs.jsonl")
        record = {"at": datetime.now(timezone.utc).isoformat(), "type": result["type"],
                  "steps": [{"tool": s["tool"], "status": s["status"]} for s in result["log"]]}
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            # O_APPEND: 여러 요청의 JSONL 기록이 덮어써지지 않는다. 질문·본문·오류 내용은 저장하지 않는다.
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
            finally:
                os.close(fd)
        except OSError:
            current_app.logger.exception("Agent 실행 로그 저장 실패")
            abort(503, description="Agent 실행 로그를 저장하지 못했습니다. 결과를 확인할 수 없습니다.")
        return jsonify(result)
    except (ValidationError, ValueError) as e:
        abort(400, description=str(e))
