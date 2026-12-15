"""업무 규칙 검증 (2겹 검증 중 두 번째 겹).

첫 번째 겹은 SDK가 합니다: tool 함수의 타입 힌트(Annotated[int, Field(ge=1)] 등)가 JSON Schema가 되고,
SDK가 호출마다 그 스키마로 인자를 검사합니다. LLM도 같은 스키마를 보고 호출하므로 실수가 줄어듭니다.

여기서는 스키마로 표현하기 어려운 규칙을 검사합니다.
- 날짜 형식과 순서, 최대 기간
- 코인 이름 → 기호 정규화("비트코인" → BTC), 지원 목록 확인
- 앞뒤 공백을 뺀 실제 글자 수
실패하면 ToolFailure("invalid_input", 한국어 설명)을 던집니다. 설명은 LLM이 읽고 입력을 고칠 수 있게 구체적으로 씁니다.
"""
from datetime import date, datetime, timedelta

from db.repository import now_kst
from mcp_server.errors import ToolFailure
from rag.aliases import normalize_coin

DEFAULT_DAYS = 7      # 기간을 안 주면 최근 7일 (주간 리포트 기본값)
MAX_DAYS = 31         # 한 번에 볼 수 있는 최대 기간. 너무 긴 기간은 결과가 커져 LLM 입력을 낭비함


def parse_day(value: str | None, label: str) -> date | None:
    if value is None or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ToolFailure("invalid_input", f"{label}은(는) YYYY-MM-DD 형식이어야 합니다. 받은 값: {value!r}") from None


def date_range(date_from: str | None, date_to: str | None, default_days: int = DEFAULT_DAYS,
               max_days: int = MAX_DAYS, required: bool = False) -> tuple[datetime, datetime] | None:
    """[시작일 0시, 끝일 다음날 0시) 구간을 돌려줍니다. 날짜는 모두 KST 기준(저장 시간도 KST).

    - 둘 다 없으면: required=True면 오늘 포함 최근 default_days일, 아니면 None(기간 제한 없음)
    - 하나만 있으면: 나머지를 default_days 기준으로 채움
    """
    start, end = parse_day(date_from, "date_from"), parse_day(date_to, "date_to")
    if start is None and end is None:
        if not required:
            return None
        end = now_kst().date()
    if end is None:
        end = start + timedelta(days=default_days - 1)
    if start is None:
        start = end - timedelta(days=default_days - 1)
    if start > end:
        raise ToolFailure("invalid_input", f"date_from({start})이 date_to({end})보다 늦습니다.")
    days = (end - start).days + 1
    if days > max_days:
        raise ToolFailure("invalid_input", f"기간은 최대 {max_days}일까지 조회할 수 있습니다. 요청한 기간: {days}일")
    return datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())


def coin_symbol(value: str | None, allowed: list[str] | None = None) -> str | None:
    """"비트코인", "btc", "BTC" → "BTC". allowed를 주면 그 안에 있어야 함."""
    if value is None or not value.strip():
        return None
    symbol = normalize_coin(value) or value.strip().upper()
    if allowed is not None and symbol not in allowed:
        raise ToolFailure("invalid_input", f"지원하지 않는 코인입니다: {value!r}. 가능한 값: {', '.join(allowed)}")
    return symbol


def text(value: str | None, label: str, min_len: int = 1, max_len: int = 5000) -> str:
    value = (value or "").strip()
    if len(value) < min_len:
        raise ToolFailure("invalid_input", f"{label}은(는) {min_len}자 이상이어야 합니다 (공백 제외).")
    if len(value) > max_len:
        raise ToolFailure("invalid_input", f"{label}은(는) {max_len}자 이하여야 합니다. 받은 길이: {len(value)}자")
    return value
