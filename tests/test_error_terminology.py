"""사용자 노출 서버 오류·MCP 도구 문구 용어(2026-12-16 요청 8 잔여): 화면이 err.message를 그대로 보이므로 서버 오류 문구도
Notebook(게시글·노트)·Sticky Memo(댓글·note)·Page Flags(태그)를 쓴다. 내부 필드·API·AI 프롬프트·RAG 문서 구조는 검사하지 않는다.

정적 검사: board/*.py에서 사용자에게 가는 문자열이 들어가는 호출(abort, ValidationError, jsonify, _error, _message, ToolError,
server.tool 설명)의 인자와, 그 인자로 쓰인 모듈 상수를 모은다. 동작 검사: 실제 HTTP 응답 문구 몇 개."""
import ast
import re
from pathlib import Path

from board import create_app

BOARD = Path(__file__).resolve().parent.parent / "board"
OLD = re.compile(r"게시글|노트|댓글|태그|(?<![A-Za-z_-])note(?![A-Za-z_-])")
HANGUL = re.compile(r"[가-힣]")
USER_CALLS = {"abort", "ValidationError", "jsonify", "_error", "_message", "ToolError", "tool", "_read"}
LABEL_CALLS = {"_text", "_section_label"}


def _call_name(node):
    f = node.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def _strings(node):
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def user_strings(tree):
    constants = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, (ast.Constant, ast.BinOp, ast.JoinedStr)):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    constants[target.id] = " ".join(_strings(stmt.value))
    found = []
    for node in ast.walk(tree):
        # 입력 검증 레이블(_text(..., "note"))은 한글 없이도 '{레이블}은(는) …' 오류 문구가 되므로 따로 표시해 모은다.
        if isinstance(node, ast.Call) and _call_name(node) in LABEL_CALLS and node.args:
            found += [f"레이블:{v}" for v in _strings(node.args[-1])]
        if isinstance(node, ast.Call) and _call_name(node) in USER_CALLS:
            for arg in [*node.args, *(k.value for k in node.keywords)]:
                found += _strings(arg)
                found += [constants[n.id] for n in ast.walk(arg) if isinstance(n, ast.Name) and n.id in constants]
    return found


def offenders(source):
    return [s for s in user_strings(ast.parse(source)) if (HANGUL.search(s) or s.startswith("레이블:")) and OLD.search(s)]


def test_checker_catches_old_terms_in_user_calls_and_ignores_prompts_and_comments():
    src = ('NOT_FOUND = "게시글을 찾을 수 없습니다."\n'
           'PROMPT = "노트 본문을 요약하라"  # 노트\n'
           'def f():\n    abort(404, description=NOT_FOUND)\n'
           '    raise ValidationError(f"각 태그는 {n}자")\n'
           '    chat.generate(PROMPT, "노트")\n'
           '    _text(data, "body", 10, "note")\n'
           '    return jsonify(error={"message": "새 Notebook"})\n')
    assert offenders(src) == ["게시글을 찾을 수 없습니다.", "각 태그는 ", "레이블:note"]


def test_no_old_terms_in_user_visible_server_and_mcp_strings():
    found = [f"{p.name}: {s}" for p in sorted(BOARD.glob("*.py")) for s in offenders(p.read_text())]
    assert found == []


def test_http_errors_use_new_terms():
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    web = app.test_client()
    bad_tags = web.post("/api/posts", json={"title": "t", "body": "b", "tags": ["a", "b", "c", "d"]}).get_json()
    assert "Page Flags" in bad_tags["error"]["message"] and "태그" not in bad_tags["error"]["message"]
    bad_note = web.post("/api/posts/" + "a" * 24 + "/comments", json={"body": " "}).get_json()
    assert "Sticky Memo" in bad_note["error"]["message"]
