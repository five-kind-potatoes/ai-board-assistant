"""Agent 2단계 (3/4): 최종 답변 검사 (결정 6). LLM 출력은 믿지 않고 코드가 확인합니다.

1. parse_final:        최종 답변 JSON 꺼내기. 형식이 깨져도 답을 버리지 않고 텍스트로 살림
2. unsupported_numbers: 답변 속 숫자가 이번 실행의 tool 결과(또는 사용자 입력)에 있었는지
   → 없던 숫자가 있으면 LLM이 지어낸 값일 수 있으므로 고정 문장으로 멈춤 (재시도 없음: 무료 한도 절약)
3. missing_required:   꼭 불렀어야 할 tool을 안 불렀는지
"""
import json
import re

# ---------------------------------------------------------------------------
# 1. 최종 답변 JSON
# ---------------------------------------------------------------------------

def parse_final(text: str) -> dict | None:
    """'```json ... ```'으로 감싸거나 앞뒤에 말을 붙여도 첫 { 부터 마지막 } 까지를 JSON으로 읽어 봅니다."""
    start, end = text.find("{"), text.rfind("}")
    while 0 <= start < end:
        try:
            data = json.loads(text[start:end + 1])
            return data if isinstance(data, dict) else None
        except ValueError:
            # "{{ ... }}"처럼 중괄호를 겹쳐 쓴 경우: 바깥 한 겹씩 벗겨 다시 시도
            if text[start + 1:start + 2] == "{" and text[end - 1:end] == "}":
                start, end = start + 1, end - 1
                continue
            return None
    return None


# ---------------------------------------------------------------------------
# 2. 숫자 검사
# ---------------------------------------------------------------------------

# "1억 4천만", "1억 4,000만", "9500만" 같은 한국어 금액 단위
_KO_MONEY = re.compile(r"(?:(\d+(?:\.\d+)?)\s*억)?\s*(?:(\d+(?:,\d{3})*|\d+(?:\.\d+)?)\s*(천만|백만|만))?")
_PLAIN = re.compile(r"(?<![\d.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\d.,])\d+(?:\.\d+)?")
_UNIT = {"만": 1e4, "백만": 1e6, "천만": 1e7}
_CITATION = re.compile(r"\[#\d+\]")                     # [#12] 글 번호 표시는 검사 대상 아님


def extract_numbers(text: str) -> list[float]:
    """텍스트 속 숫자들을 값으로. 한국어 금액 단위는 원 단위 값으로 바꿉니다 (1억 4천만 → 140000000)."""
    text = _CITATION.sub(" ", text)
    values, spans = [], []
    for m in _KO_MONEY.finditer(text):
        if not (m.group(1) or m.group(3)):
            continue
        v = float(m.group(1) or 0) * 1e8
        if m.group(2):
            v += float(m.group(2).replace(",", "")) * _UNIT[m.group(3)]
        values.append(v)
        spans.append(m.span())
    for m in _PLAIN.finditer(text):
        if any(a <= m.start() < b for a, b in spans):    # 이미 금액으로 읽은 부분
            continue
        values.append(float(m.group(0).replace(",", "")))
    return values


def _collect(obj, out: list[float]) -> None:
    """tool 결과 dict 안의 모든 숫자 (문자열 속 숫자 포함: 날짜, 제목 속 숫자)."""
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, str):
        out.extend(extract_numbers(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect(v, out)


def _close(a: float, b: float) -> bool:
    """반올림·"약 1억 4천만"처럼 줄여 쓴 값을 허용: 1000 이상은 1% 이내, 작은 소수는 0.05 이내.
    퍼센트는 1.234 → 1.2처럼 반올림하므로 절대 오차로 봅니다.
    부호는 보지 않습니다: tool은 -0.3(등락률)으로 주고 답변은 "0.3% 하락"으로 쓰기 때문 (실제 실행에서 발견)."""
    a, b = abs(a), abs(b)
    if abs(a) >= 1000 or abs(b) >= 1000:
        return abs(a - b) <= 0.01 * max(abs(a), abs(b))
    return abs(a - b) <= 0.051


def unsupported_numbers(answer: str, sources: list) -> list[float]:
    """answer 속 숫자 중 sources(tool 결과들, 사용자 입력)에 근거가 없는 것.

    10 이하의 작은 정수는 검사하지 않습니다 ("3개 글", "2가지 이유"처럼 LLM이 세어서 쓰는 수).
    """
    known: list[float] = []
    _collect(sources, known)
    bad = []
    for v in extract_numbers(answer):
        if v.is_integer() and 0 <= v <= 10:
            continue
        if not any(_close(v, k) for k in known):
            bad.append(v)
    return bad


# ---------------------------------------------------------------------------
# 3. 필수 tool
# ---------------------------------------------------------------------------

def missing_required(mode: str, called: list[str], outcomes: dict[str, list]) -> list[str]:
    """mode별로 꼭 불렀어야 하는 tool 중 빠진 것.

    chat:        아무 tool이든 1번 이상 (과제: "RAG 또는 MCP tool을 최소 1회 이상 호출")
    check_draft: detect_duplicate, suggest_tags. 그리고 중복 후보가 있었으면 get_post까지
                 (과제 10. 통합 시나리오 4번: "MCP tool로 관련 게시글 상세 정보를 가져온다")
    """
    if mode == "chat":
        return [] if called else ["(tool 1개 이상)"]
    need = ["detect_duplicate", "suggest_tags"]
    dup = outcomes.get("detect_duplicate") or []
    if any(isinstance(d, dict) and d.get("candidates") for d in dup):
        need.append("get_post")
    return [n for n in need if n not in called]
