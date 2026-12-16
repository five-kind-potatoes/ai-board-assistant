"""tool 오류 형식: 웹 API와 같은 {"error": 코드, "message": 한국어 설명}.

MCP에서 tool 실패는 "프로토콜 오류"가 아니라 "결과"로 돌려줍니다 (CallToolResult.is_error=True).
그래야 호출한 LLM이 실패 이유를 읽고 다른 방법을 고르거나, 최종 답변에 실패 이유를 적을 수 있습니다.
"""
import json

from mcp.server.mcpserver.exceptions import ToolError

# 오류 코드 목록. Agent(Day 5)는 code를 보고 재시도 여부를 정합니다.
#   invalid_input        입력값이 규칙에 맞지 않음 → 입력을 고쳐서 다시 호출
#   not_found            없는 글 ID, 없는 tool 이름
#   upstream_unavailable 업비트·Gemini·색인 등 바깥 쪽 문제 → 같은 입력 재시도는 의미 없음
#   rate_limited         우리 서버가 정한 호출 한도 초과 → 잠시 뒤
#   internal             예상 못 한 서버 오류 (자세한 내용은 로그에만)
ERROR_CODES = ("invalid_input", "not_found", "upstream_unavailable", "rate_limited", "internal")


class ToolFailure(ToolError):
    """tool 함수가 "예상한 실패"를 알릴 때 던집니다.

    SDK의 ToolError를 상속하는 이유: SDK는 ToolError를 "의도한 실패"로 보고 메시지를 그대로 전달하지만,
    그 밖의 예외는 "크래시"로 보고 내용을 숨깁니다(서버 내부 정보가 새지 않도록).
    """

    def __init__(self, code: str, message: str):
        assert code in ERROR_CODES, code
        super().__init__(message)
        self.code, self.message = code, message


def error_json(code: str, message: str) -> str:
    return json.dumps({"error": code, "message": message}, ensure_ascii=False)
