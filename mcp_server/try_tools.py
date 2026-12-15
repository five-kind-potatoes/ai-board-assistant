"""tool을 하나씩 직접 불러 보고 요청/응답을 출력하는 스크립트 (과제: "로컬 script로 tool 요청과 응답 확인").

    # 1) 서버 객체를 이 프로세스 안에서 만들어 호출 (도커 web 컨테이너 안에서)
    docker compose exec web python -m mcp_server.try_tools
    # 2) 떠 있는 MCP 서버(compose의 mcp 서비스)에 HTTP로 접속해서 호출
    docker compose exec web python -m mcp_server.try_tools --url http://mcp:8000/mcp
    # 특정 tool만, 인자를 직접 줘서
    docker compose exec web python -m mcp_server.try_tools --tool get_post --args '{"post_id": 1}'

detect_duplicate는 Gemini 임베딩을 1번 부릅니다 (무료 한도 소모). --skip-gemini로 뺄 수 있습니다.
"""
import argparse
import json
import sys

import anyio
from mcp import Client

# 기본 시나리오: tool마다 정상 호출 1번 + 일부러 틀린 호출 1번 (오류 형식 확인용)
SCENARIO = [
    ("search_posts", {"query": "ETF", "limit": 3}),
    ("search_posts", {"date_from": "2026-12-11", "date_to": "2026-12-01"}),          # 오류: 날짜 순서
    ("get_post", {"post_id": 1, "max_comments": 3}),
    ("get_post", {"post_id": 999999}),                                                 # 오류: 없는 글
    ("get_sentiment_stats", {}),
    ("get_price", {"symbols": ["비트코인", "ETH"]}),
    ("get_price", {"symbols": ["PEPE"]}),                                              # 오류: 지원 안 함
    ("suggest_tags", {"title": "이더리움 ETF 승인 기대", "body": "규제 완화 기대로 ETF 자금 유입이 늘고 있습니다."}),
    ("detect_duplicate", {"title": "비트코인 ETF 자금 유입 계속", "body": "비트코인 현물 ETF에 며칠째 자금이 들어오고 있습니다."}),
]


def short(text: str, limit: int = 1200) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n… ({len(text) - limit}자 생략)"


async def run(target, calls) -> None:
    async with Client(target) as client:
        tools = (await client.list_tools()).tools
        print(f"== tool {len(tools)}개: {', '.join(t.name for t in tools)}\n")
        for name, args in calls:
            print(f"--> {name} {json.dumps(args, ensure_ascii=False)}")
            result = await client.call_tool(name, args)
            mark = "ERROR" if result.is_error else "OK"
            print(f"<-- {mark}\n{short(result.content[0].text)}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MCP tool을 직접 호출해 봅니다.")
    parser.add_argument("--url", help="떠 있는 MCP 서버 주소 (예: http://mcp:8000/mcp). 없으면 이 프로세스 안에서 서버를 만듦")
    parser.add_argument("--tool", help="이 tool 하나만 호출")
    parser.add_argument("--args", default="{}", help="--tool의 인자 (JSON)")
    parser.add_argument("--skip-gemini", action="store_true", help="Gemini를 부르는 detect_duplicate는 건너뜀")
    opts = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")       # 윈도우 터미널에서 한글 깨짐 방지
    calls = [(opts.tool, json.loads(opts.args))] if opts.tool else SCENARIO
    if opts.skip_gemini:
        calls = [c for c in calls if c[0] != "detect_duplicate"]

    if opts.url:
        target = opts.url
    else:
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass
        from db.session import init_engine
        from mcp_server.server import build_server
        init_engine()
        target = build_server()
    anyio.run(run, target, calls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
