# logs/

> **한눈에**: 실행하면 쌓이는 로그 폴더 (과제 8·9의 로그 요구사항). `*.log`, `*.jsonl`은 커밋하지 않음.

| 파일 | 쓰는 곳 | 형식 |
| --- | --- | --- |
| `mcp_tools.jsonl` | `mcp_server/tool_log.py` | MCP tool 호출 1번 = JSON 1줄. 5MB마다 `.1`, `.2`, `.3`으로 밀려남 |
| `agent_runs.jsonl` | `agent/run_log.py` | Agent 실행 1번 = JSON 1줄 (질문, 라운드별 tool, 결과, 실패 이유) |
| `collector.log` | `collector/` | 수집 회차별 결과 |

```powershell
Get-Content logs\agent_runs.jsonl -Tail 3 -Encoding UTF8
Get-Content logs\mcp_tools.jsonl -Tail 5 -Encoding UTF8
```
