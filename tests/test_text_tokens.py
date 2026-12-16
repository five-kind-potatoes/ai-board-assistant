"""글자 색 위계: 본문(--text) > 보조(--muted) > 약한 안내(--subtle), 강조(--accent). 규칙은 팔레트가 아니라 의미 토큰을 쓴다."""
import re
from pathlib import Path

from tests.test_theme import contrast, resolve, root_vars

CSS = Path(__file__).resolve().parent.parent.joinpath("board", "static", "style.css").read_text(encoding="utf-8")
RULES = re.sub(r":root\s*{.*?}", "", CSS, count=1, flags=re.S)


def test_semantic_text_tokens_alias_palette_and_keep_contrast():
    vars_ = root_vars()
    assert vars_["--accent"] == "var(--color-node-left)" and vars_["--subtle"] == "var(--color-fog)"
    for name in ("--text", "--muted", "--subtle", "--accent"):
        for bg in ("--bg", "--color-cosmos-start", "--color-cosmos-end"):
            assert contrast(resolve(name, vars_), resolve(bg, vars_)) >= 4.5, (name, bg)
    # 위계: 약한 안내는 보조 글자보다 덜 밝다
    assert contrast(resolve("--subtle", vars_), resolve("--bg", vars_)) < contrast(resolve("--muted", vars_), resolve("--bg", vars_))


def test_text_color_rules_use_semantic_tokens_not_raw_palette():
    raw = re.findall(r"(?<![-\w])color:\s*var\((--color-(?:node-left|fog|pale-mist|smoke))\)", RULES)
    assert raw == [], raw
