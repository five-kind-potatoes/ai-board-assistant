"""tool 호출 로그: logs/mcp_tools.jsonl 에 호출 1번 = JSON 1줄.

JSON Lines로 남기는 이유: 사람이 읽기도 쉽고, 나중에 `jq`나 파이썬으로 "어떤 tool이 얼마나 실패했나"를
바로 집계할 수 있습니다. 파일이 5MB를 넘으면 mcp_tools.jsonl.1 ... 로 밀어내고 최대 3개까지 보관합니다.

보안: 인자는 그대로 남기되 긴 문자열은 자릅니다(초안 본문 전체를 로그에 쌓지 않음).
API 키 같은 비밀값은 tool 인자로 오지 않으므로 로그에도 남지 않습니다.
"""
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

KST = timezone(timedelta(hours=9))
ARG_MAX_CHARS = 200
DEFAULT_PATH = "logs/mcp_tools.jsonl"


def log_path() -> str:
    return os.getenv("MCP_TOOL_LOG", DEFAULT_PATH)


def shorten(value):
    """로그용으로 인자를 줄입니다. 문자열은 200자까지, 리스트·딕셔너리는 안쪽까지 같은 규칙."""
    if isinstance(value, str) and len(value) > ARG_MAX_CHARS:
        return value[:ARG_MAX_CHARS] + f"…(+{len(value) - ARG_MAX_CHARS}자)"
    if isinstance(value, list):
        return [shorten(v) for v in value[:20]]
    if isinstance(value, dict):
        return {k: shorten(v) for k, v in list(value.items())[:20]}
    return value


def result_count(data) -> int | None:
    """결과에 항목이 몇 개였는지 (검색 결과 수 등). 로그에서 "0건 검색"을 찾기 쉽게 하려는 것."""
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("count"), int):
        return data["count"]
    for key in ("posts", "prices", "candidates", "tags"):
        if isinstance(data.get(key), list):
            return len(data[key])
    return None


class ToolCallLogger:
    def __init__(self, path: str | None = None, max_bytes: int = 5_000_000, backups: int = 3):
        self.path = Path(path or log_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 다른 로거와 섞이지 않게 파일마다 전용 로거를 만듭니다 (테스트에서 임시 경로를 여러 개 써도 안전).
        self._logger = logging.getLogger(f"mcp_tools.{self.path.resolve()}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        if not self._logger.handlers:
            handler = RotatingFileHandler(self.path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)

    def write(self, *, call_id: str, tool: str, args: dict, status: str, duration_ms: int,
              error_code: str | None = None, error_message: str | None = None, count: int | None = None,
              detail: str | None = None) -> dict:
        record = {
            "ts": datetime.now(KST).isoformat(timespec="milliseconds"),
            "call_id": call_id,
            "tool": tool,
            "args": shorten(args),
            "status": status,                 # ok | error
            "duration_ms": duration_ms,
        }
        if count is not None:
            record["result_count"] = count
        if error_code:
            record["error_code"] = error_code
            record["error_message"] = error_message
        if detail:
            record["detail"] = detail         # internal 오류의 실제 예외 (호출한 쪽에는 보내지 않음)
        self._logger.info(json.dumps(record, ensure_ascii=False, default=str))
        return record
