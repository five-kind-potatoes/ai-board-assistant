"""게시판 MCP 서버(stdio): 현재는 기본 도구 save_markdown_note 하나만 노출한다(과제의 tool 3개 목표는 미완료).

실행: 게시판 서버(`.venv/bin/python run.py`, 기본 http://127.0.0.1:5001)를 먼저 켠 뒤 `.venv/bin/python -m board.mcp_server`.
이 프로세스는 Mongo·Chroma·Gemini를 직접 쓰지 않고 실행 중인 게시판 서버의 웹 API로 저장한다(같은 색인·그래프 경로).
설정: BOARD_API_URL(로컬 http 원점만, 기본 http://127.0.0.1:5001), BOARD_API_TIMEOUT(초, 기본 120: AI 응답 포함).
stdout은 MCP 프로토콜이 쓰므로 호출 로그(board.mcp)는 stderr로 보낸다.
"""
import json
import logging
import os

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from .mcp_tools import BoardClient, save_markdown_note


def build_server(client):
    server = FastMCP("ai-board")

    @server.tool(name="save_markdown_note",
                 description="Markdown 노트 한 건을 받아 게시판 서버의 AI 점검으로 제목·태그(최대 3개)를 만들고 새 글로 저장한다. "
                             "저장 즉시 서버가 RAG 색인과 그래프 계산에 넣는다. 파일 경로나 여러 건은 받지 않는다. "
                             "save_unconfirmed 오류면 다시 호출하기 전에 글이 이미 저장됐는지 확인한다.")
    def save_markdown_note_tool(markdown: str) -> str:
        result = save_markdown_note(client, markdown)
        if not result["ok"]:
            raise ToolError(f"{result['error']['code']}: {result['error']['message']}")
        return json.dumps(result, ensure_ascii=False)

    return server


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")  # stderr
    client = BoardClient(os.environ.get("BOARD_API_URL", "http://127.0.0.1:5001"),
                         float(os.environ.get("BOARD_API_TIMEOUT", "120")))
    build_server(client).run()


if __name__ == "__main__":
    main()
