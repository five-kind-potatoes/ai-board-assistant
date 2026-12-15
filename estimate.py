"""
estimate.py - '나 얼마 받아?' 합계 계산 (app.py /api/estimate와 mcp_server.py estimate_benefit이 같이 씀)
화면 숫자와 Agent 숫자가 항상 같도록 계산 함수를 한곳에 둠. Flask를 import하지 않아 MCP 서버가 가볍게 불러 씀.
"""
import re

import db
from scripts.import_youth_api import SKIP_WORDS

AMOUNT_TEXT_RE = re.compile(r"\d[\d,]*\s*(?:억|천만|백만|십만|만|천)?\s*원(?!\s*(?:이하|이상|미만|초과))")
RATE_TEXT_RE = re.compile(r"(?:이자|이율|금리|환급|할인|감면)[^\n]{0,20}?\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?\s*%[^\n]{0,10}?(?:이자|환급|할인|감면|지원)")


def is_cash(p):
    """합계에 넣을 수 있는 현금성 지원인지 (금액이 있고 대출이 아닌 것)"""
    return bool(p.get("support_amount")) and "대출" not in (p.get("support_type") or "")


def is_etc(p):
    """'기타' = 대출이 아니고, 금액도 없고, 금액 직접 확인 대상도 아닌 정책 (행사·현물·교육 등). 결과 화면 기타 칸·게시판 기타 탭 공통"""
    return p.get("apply_type") != "loan" and not is_cash(p) and not amount_unclear(p)


def amount_unclear(p):
    """금액 칸은 비었지만 지원내용에 금액·이율이 적힌 정책 (시급, 이자 %, 실비 등 1년 금액으로 못 셈) → '금액 직접 확인'"""
    m = re.search(r"원문 요약: (.*?)(?:\n\n추가 자격:|\n\n※ 출처:|$)", p.get("body") or "", re.S)
    text = m.group(1) if m else (p.get("body") or "")
    for line in re.split(r"[\n/○❍•▪■□◆◇※]", text):
        # '소득 무관' 같은 자격 문구는 건너뛰지 않음 (소득 기준은 중위소득 줄로 따로 거름)
        if any(w in line.replace(" ", "") for w in SKIP_WORDS if w != "소득") or "중위소득" in line:   # 사업비·예산·소득 기준 줄은 받는 돈 아님
            continue
        if AMOUNT_TEXT_RE.search(line) or RATE_TEXT_RE.search(line):
            return True
    return False


def summarize(posts):
    """금액 있는 정책 목록 → {합계, 정책 목록}"""
    return {
        "total": sum(p["support_amount"] for p in posts),  # 1년 기준 최대액 합 (연 기준, import_youth_api.parse_amount)
        "posts": posts,
    }


def summarize_loan(posts):
    """대출은 받는 돈이 아니라 빌리는 한도 → 합산하지 않고 가장 큰 한도만 표시"""
    return {
        "max_limit": max((p["support_amount"] or 0 for p in posts), default=0),
        "posts": posts,
    }


def calc_estimate(age, sido, category, status, income, gender, sigungu):
    """조건 → 자동 지급·신청 시·대출·기타 박스. /api/estimate 응답과 같은 모양
    category·sigungu가 None이면 그 조건은 안 따짐"""
    def find(t):
        return db.search_policies(age, sido, category, t, status, income, gender, sigungu)
    auto, apply = find("auto"), find("apply")
    # 금액은 적혀 있는데 산정 애매 → 원래 칸(자동 지급/신청 시)에 '금액 직접 확인'으로, 합계 제외
    unclear = lambda posts: [dict(p, amount_check=True) for p in posts if not is_cash(p) and amount_unclear(p)]
    cash = lambda posts: [p for p in posts if is_cash(p)]
    return {
        "auto": dict(summarize(cash(auto)), posts=cash(auto) + unclear(auto)),
        "apply": dict(summarize(cash(apply)), posts=cash(apply) + unclear(apply)),
        "loan": summarize_loan(find("loan")),
        "etc": {"posts": [p for p in auto + apply if is_etc(p)]},   # 금액 없음(현물·교육 등) → 기타 칸
    }
