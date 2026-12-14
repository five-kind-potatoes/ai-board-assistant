"""키워드 규칙으로 흉내 내는 가짜 분류기 (API 호출 0).

용도: 키 없이 `python -m sentiment.classify --fake`로 흐름을 연습하거나, 화면의 호재/악재 막대를 확인할 때.
실제 LLM과 같은 입출력 모양(시스템 규칙 + <articles> 메시지 → 결과 JSON)을 지켜서, classify.py는 차이를 모릅니다.
정확도는 기대하지 않습니다. 평가(evaluate.py)의 "아주 단순한 비교 기준" 정도로만 씁니다.
"""
import json
import re

from rag.llm import LLM

BULLISH_WORDS = ("inflow", "surge", "rally", "approve", "approval", "adopt", "record high", "all-time high",
                 "soar", "jump", "gain", "partnership", "listing", "buys", "accumulat", "recover")
BEARISH_WORDS = ("hack", "exploit", "outflow", "liquidat", "plunge", "crash", "lawsuit", "sue", "ban",
                 "delist", "fall", "drop", "slump", "fraud", "sanction", "stolen", "sell-off", "selloff")

_ARTICLES = re.compile(r"<articles>\s*(.*)\s*</articles>", re.S)


def keyword_label(text: str) -> str:
    t = text.lower()
    up = sum(w in t for w in BULLISH_WORDS)
    down = sum(w in t for w in BEARISH_WORDS)
    if up > down:
        return "bullish"
    if down > up:
        return "bearish"
    return "neutral"


class KeywordFakeLLM(LLM):
    model_id = "fake-keyword"

    def __init__(self):
        self.calls = 0

    def generate(self, system: str, user: str) -> str:
        self.calls += 1
        articles = json.loads(_ARTICLES.search(user).group(1))
        results = []
        for a in articles:
            label = keyword_label(f"{a['title']} {a['excerpt']}")
            results.append({"id": a["id"], "label": label, "reason_ko": "키워드 규칙으로 정한 가짜 분류입니다.",
                            "title_ko": f"[가짜 번역] {a['title']}", "summary_ko": f"[가짜 번역] {a['excerpt']}"})
        return json.dumps({"results": results}, ensure_ascii=False)
