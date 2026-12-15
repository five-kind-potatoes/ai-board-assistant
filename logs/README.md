# logs/

MCP tool 호출 로그와 Agent 실행 로그가 쌓이는 곳입니다 (과제 8, 9의 로그 요구사항). `*.log`, `*.jsonl`은 커밋하지 않습니다.

- `mcp_tools.jsonl`: MCP tool 호출 1번 = JSON 1줄 (mcp_server/tool_log.py). 5MB마다 `.1`, `.2`, `.3`으로 밀려남.
