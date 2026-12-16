"""MCP 도구 본체(SDK를 모른다): Markdown 한 건을 실행 중인 게시판 서버의 웹과 같은 HTTP 경로로 저장한다.

흐름: POST /api/editor/suggest(웹 새 글 'AI 점검'과 같은 제목·태그·구간 제목) → POST /api/posts(웹 '최종 저장'과 같은
posts_service.create_post → RagSync 즉시 색인) → GET /api/rag/posts/{id}(현재 내용의 색인 여부) → GET /api/graph/posts/{id}/links(새 글의 간선).
MCP 프로세스는 Mongo·Chroma·Gemini를 직접 열지 않는다(ARCHITECTURE 6장: 별도 프로세스가 같은 Chroma 폴더를 열지 않는다).

범위: 전달받은 텍스트 한 건만. 파일 스캔·일괄 업로드·Agent 판단은 하지 않는다. 결과는
{"ok": True, id, title, tags, index: {status, chunks}, graph_links, min_score} 또는 {"ok": False, "error": {code, message}}.
호출마다 board.mcp 로그를 남긴다(본문 내용은 남기지 않는다). 저장 요청은 다시 보내지 않는다(응답을 못 받으면 중복 위험).
"""
import json
import logging
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit

from .posts_validation import LIMITS

log = logging.getLogger("board.mcp")
TOOL = "save_markdown_note"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_RESPONSE = 5 * 1024 * 1024


class BoardConfigError(ValueError):
    """게시판 서버 주소가 로컬 http 원점이 아니다."""


class BoardUnavailable(Exception):
    """연결 자체가 안 됐다(요청이 서버에 닿지 않음)."""


class BoardTimeout(Exception):
    """요청을 보냈지만 제한 시간 안에 응답이 없다(서버가 처리했는지 알 수 없음)."""


class BoardNoResponse(Exception):
    """요청을 보낸 뒤 연결이 끊기는 등 응답을 받지 못했다(서버가 처리했는지 알 수 없음)."""


class BoardClient:
    """로컬 게시판 서버 HTTP 호출. 인증이 없는 로컬 데모라 loopback http 원점만 허용하고 프록시를 쓰지 않는다."""

    def __init__(self, base_url, timeout=120.0):
        parts = urlsplit(base_url)
        if (parts.scheme != "http" or parts.hostname not in LOCAL_HOSTS or parts.username or parts.password
                or parts.path not in ("", "/") or parts.query or parts.fragment):
            raise BoardConfigError("BOARD_API_URL은 로컬 http 원점이어야 합니다(예: http://127.0.0.1:5001).")
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, method, path, body=None):
        """(상태 코드, JSON 또는 None). 연결 실패·시간 초과·응답 없음은 각각 예외로 구분한다."""
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as res:
                return res.status, _json(res.read(MAX_RESPONSE))
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read(MAX_RESPONSE))
        except urllib.error.URLError as e:
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                raise BoardTimeout() from e
            if isinstance(e.reason, (ConnectionRefusedError, socket.gaierror)):
                raise BoardUnavailable() from e
            raise BoardNoResponse() from e
        except (TimeoutError, socket.timeout) as e:
            raise BoardTimeout() from e
        except OSError as e:  # 보낸 뒤 끊김(RemoteDisconnected·ConnectionResetError 등)
            raise BoardNoResponse() from e


def _json(raw):
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _message(data, default):
    error = data.get("error") if isinstance(data, dict) else None
    return error.get("message") or default if isinstance(error, dict) else default


def _error(code, message, started):
    log.warning("tool=%s status=error code=%s ms=%d", TOOL, code, (time.monotonic() - started) * 1000)
    return {"ok": False, "error": {"code": code, "message": message}}


def save_markdown_note(client, markdown):
    started = time.monotonic()
    if not isinstance(markdown, str) or not markdown.strip() or len(markdown) > LIMITS["body"]:
        return _error("invalid_input", f"markdown은 비어 있지 않은 {LIMITS['body']}자 이하 문자열이어야 합니다.", started)

    # 1) 웹 새 글의 'AI 점검'과 같은 요청. 저장하지 않으므로 실패·시간 초과면 그냥 멈춘다.
    try:
        status, suggested = client.request("POST", "/api/editor/suggest", {"body": markdown})
    except BoardUnavailable:
        return _error("server_unavailable", f"게시판 서버({client.base})에 연결할 수 없습니다. 서버를 켠 뒤 다시 시도해 주세요. "
                      "저장하지 않았습니다.", started)
    except (BoardTimeout, BoardNoResponse):
        return _error("timeout", "AI 제목·태그 응답을 받지 못했습니다. 저장하지 않았습니다.", started)
    if status != 200 or not isinstance(suggested, dict):
        code = "invalid_input" if status in (400, 413) else "suggest_failed"
        return _error(code, _message(suggested, f"AI 제목·태그를 만들지 못했습니다(HTTP {status}).") + " 저장하지 않았습니다.",
                      started)

    # 2) 웹 '최종 저장'과 같은 요청: 서버의 create_post가 저장하고 같은 프로세스의 RagSync가 바로 색인한다.
    data = {"title": suggested["title"], "body": markdown, "tags": suggested["tags"],
            "section_titles": {s["hash"]: s["title"] for s in suggested.get("sections", [])}}
    try:
        status, post = client.request("POST", "/api/posts", data)
    except BoardUnavailable:
        return _error("server_unavailable", "저장 직전 게시판 서버 연결이 끊겼습니다. 저장하지 않았습니다.", started)
    except (BoardTimeout, BoardNoResponse):
        # 서버가 이미 저장했을 수 있다. 자동 재시도는 중복 글을 만들 수 있어 하지 않는다.
        return _error("save_unconfirmed", f"저장 응답을 받지 못했습니다. 글이 저장됐을 수 있으니 다시 시도하기 전에 "
                      f"게시판 목록에서 '{data['title']}' 글이 있는지 확인해 주세요.", started)
    if status != 201 or not isinstance(post, dict) or "id" not in post:
        code = "invalid_input" if status in (400, 413) else "save_failed"
        return _error(code, _message(post, f"글을 저장하지 못했습니다(HTTP {status})."), started)

    # 3) 저장은 끝났다. 색인·간선 확인 실패는 저장 결과를 바꾸지 않고 '모름'으로 알린다(웹 저장과 같은 계약).
    index, links, min_score = _index_status(client, post["id"]), None, None
    try:
        status, graph = client.request("GET", f"/api/graph/posts/{quote(post['id'], safe='')}/links")
        if status == 200 and isinstance(graph, dict):
            min_score, links = graph.get("min_score"), graph.get("links", [])
    except (BoardUnavailable, BoardTimeout, BoardNoResponse):
        pass
    log.info("tool=%s status=ok post_id=%s tags=%d index=%s links=%s ms=%d", TOOL, post["id"], len(post["tags"]),
             index["status"], "unknown" if links is None else len(links), (time.monotonic() - started) * 1000)
    return {"ok": True, "id": post["id"], "title": post["title"], "tags": post["tags"], "index": index,
            "graph_links": links, "min_score": min_score}


def _index_status(client, post_id):
    try:
        status, data = client.request("GET", f"/api/rag/posts/{quote(post_id, safe='')}")
    except (BoardUnavailable, BoardTimeout, BoardNoResponse):
        return {"status": "unknown", "chunks": None}
    if status != 200 or not isinstance(data, dict):
        return {"status": "unknown", "chunks": None}  # 503: 서버 RAG 꺼짐
    return {"status": data["status"], "chunks": data["chunks"]}
