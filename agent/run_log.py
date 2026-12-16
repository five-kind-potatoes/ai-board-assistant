"""Agent 실행 로그: logs/agent_runs.jsonl 에 실행 1번 = JSON 1줄 (결정 7).

MCP 호출 로그(logs/mcp_tools.jsonl)와 같은 방식(JSON Lines, 5MB마다 회전, 긴 인자는 200자로 자름)입니다.
한 줄에 질문, 라운드별 tool·인자·오류 코드, 복구 여부, 최종 상태, 걸린 시간이 모두 들어 있어서
실패한 질문을 그대로 꺼내 테스트 케이스로 만들 수 있습니다.

MCP 로그와 잇기: MCP 서버의 call_id는 그쪽 로그에만 있으므로, 같은 시각(ts)과 tool 이름으로 맞춰 봅니다.

    {"ts": "...", "run_id": "a1b2c3", "mode": "chat", "question": "BTC 지금 얼마야?",
     "request_type": "price", "status": "ok", "reason": null, "recovered": false,
     "rounds": [{"round": 1, "llm_ms": 820, "calls": [{"tool": "get_price", "args": {...}, "status": "ok", "duration_ms": 35}]}],
     "used_tools": ["get_price"], "llm_calls": 2, "duration_ms": 1630}
"""
import json
import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from mcp_server.tool_log import KST, shorten

DEFAULT_PATH = "logs/agent_runs.jsonl"


def log_path() -> str:
    return os.getenv("AGENT_RUN_LOG", DEFAULT_PATH)


class AgentRunLogger:
    def __init__(self, path: str | None = None, max_bytes: int = 5_000_000, backups: int = 3):
        self.path = Path(path or log_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = logging.getLogger(f"agent_runs.{self.path.resolve()}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        if not self._logger.handlers:
            handler = RotatingFileHandler(self.path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)

    def write(self, record: dict) -> dict:
        record = {"ts": datetime.now(KST).isoformat(timespec="milliseconds"), **shorten_record(record)}
        self._logger.info(json.dumps(record, ensure_ascii=False, default=str))
        return record


def shorten_record(record: dict) -> dict:
    """질문·초안·인자의 긴 문자열을 줄입니다. 답변 전문은 남기지 않고 앞부분만 (로그가 커지지 않게)."""
    out = dict(record)
    for key in ("question", "answer", "rejected_answer"):
        if isinstance(out.get(key), str):
            out[key] = shorten(out[key])
    out["rounds"] = [
        {**r, "calls": [{**c, "args": shorten(c.get("args", {}))} for c in r.get("calls", [])]}
        for r in record.get("rounds", [])
    ]
    return out
