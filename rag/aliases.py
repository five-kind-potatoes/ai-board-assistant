"""코인 별칭 정규화: "ETH" / "이더리움" / "Ethereum" → "ETH".

왜 필요한가
-----------
사용자는 같은 코인을 여러 방식으로 씁니다. 임베딩은 "ETH"와 "이더리움"을 대체로
가깝게 놓지만 항상 그렇지는 않고, 메타데이터 필터(coin_ETH == True)는 정확한 기호가
필요합니다. 그래서 두 군데서 정규화합니다.

1. 문서 쪽 (rag/documents.py): 문서 텍스트에 기호와 이름을 모두 씁니다.
   "코인: ETH(이더리움, Ethereum)" → 어느 표기로 물어도 임베딩 검색에 잡힘.
2. 질문 쪽 (4단계 검색): 질문에서 코인 언급을 찾아 정확한 메타데이터 필터로 바꿉니다.

매칭 규칙 (각각 실제 오탐/누락 사례를 막습니다. 테스트 참고):
- 긴 별칭부터: "비트코인캐시"는 BCH여야 합니다. BTC + "캐시"가 되면 안 됩니다.
- 영문 별칭은 단어 경계 필요: "SOLUTION" 안의 "SOL"은 무시.
- 한글 별칭은 "왼쪽"에 한글 음절이 붙어 있으면 무시: "레이더"의 "이더"는 무시.
  오른쪽 조사("이더리움이", "비트코인은")는 한국어에서 정상이라 검사하지 않습니다.
- "솔"처럼 너무 짧고 애매한 별칭("솔직히")은 아예 표에 넣지 않습니다.
"""
import re

# 기호 → 별칭 목록. 첫 번째는 한글 표시 이름, 두 번째는 영문 이름입니다.
# 별칭은 2글자 이상, 다른 뜻으로 거의 안 쓰이는 것만 넣습니다.
COIN_ALIASES: dict[str, list[str]] = {
    "BTC": ["비트코인", "Bitcoin", "XBT"],
    "ETH": ["이더리움", "Ethereum", "이더", "Ether"],
    "XRP": ["리플", "Ripple", "엑스알피"],
    "SOL": ["솔라나", "Solana"],
    "DOGE": ["도지코인", "Dogecoin", "도지"],
    "USDT": ["테더", "Tether"],
    "USDC": ["유에스디코인", "USD Coin"],
    # 긴 별칭 우선 매칭이 BTC/ETH와 구분할 수 있도록 넣어 둠
    # ("비트코인캐시"는 "비트코인"이 아님).
    "BCH": ["비트코인캐시", "Bitcoin Cash"],
    "ETC": ["이더리움클래식", "Ethereum Classic"],
}

_HANGUL = "가-힣"


def _build_patterns() -> list[tuple[re.Pattern, str]]:
    """별칭(과 기호)마다 정규식을 하나씩 만듭니다. 긴 별칭이 먼저 오게 정렬합니다."""
    entries: list[tuple[str, str]] = []
    for symbol, aliases in COIN_ALIASES.items():
        entries.append((symbol, symbol))
        entries.extend((alias, symbol) for alias in aliases)
    entries.sort(key=lambda e: len(e[0]), reverse=True)

    patterns = []
    for alias, symbol in entries:
        escaped = re.escape(alias).replace(r"\ ", r"\s+")
        if re.search(f"[{_HANGUL}]", alias):
            # 한글: 바로 왼쪽에 한글 음절이 없어야 함. 오른쪽은 아무거나(조사) 허용.
            regex = rf"(?<![{_HANGUL}]){escaped}"
        else:
            # 영문: 양쪽 모두 단어 경계, 대소문자 무시.
            regex = rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])"
        patterns.append((re.compile(regex, re.IGNORECASE), symbol))
    return patterns


_PATTERNS = _build_patterns()


def normalize_coin(term: str) -> str | None:
    """단어 하나 → 기호. "eth", "이더리움", " Ethereum " → "ETH". 모르면 None."""
    key = term.strip().lower()
    if not key:
        return None
    for symbol, aliases in COIN_ALIASES.items():
        if key == symbol.lower() or key in (a.lower() for a in aliases):
            return symbol
    return None


def find_coins(text: str) -> list[str]:
    """자유로운 문장에서 언급된 코인을 모두 찾습니다 (처음 나온 순서대로).

    긴 별칭 우선: 긴 별칭이 차지한 구간 안의 짧은 별칭은 무시합니다
    ("비트코인캐시" → BCH만, BTC는 안 잡힘).
    """
    claimed: list[tuple[int, int]] = []
    hits: list[tuple[int, str]] = []
    for pattern, symbol in _PATTERNS:  # 이미 긴 별칭 순으로 정렬돼 있음
        for m in pattern.finditer(text):
            start, end = m.span()
            if any(start < c_end and c_start < end for c_start, c_end in claimed):
                continue  # 더 긴 별칭이 이미 차지한 구간과 겹치면 건너뜀
            claimed.append((start, end))
            hits.append((start, symbol))
    ordered: list[str] = []
    for _, symbol in sorted(hits):
        if symbol not in ordered:
            ordered.append(symbol)
    return ordered


def coin_label(symbol: str) -> str:
    """기호 → 문서에 쓸 표기: "ETH(이더리움, Ethereum)".

    표에 없는 기호는 그대로 둡니다. 새 코인이 생겨도 색인이 멈추지 않게 하기 위해서입니다.
    """
    symbol = symbol.strip().upper()
    aliases = COIN_ALIASES.get(symbol)
    if not aliases:
        return symbol
    return f"{symbol}({aliases[0]}, {aliases[1]})"
