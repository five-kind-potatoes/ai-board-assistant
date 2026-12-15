"""첨부된 Active Theory 토큰과 게시판 테마의 대비를 확인한다."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "board" / "static" / "style.css").read_text()
PALETTE = {
    "--color-void-black": "#000000",
    "--color-ghost-white": "#ffffff",
    "--color-ash-border": "#4d4d4d",
    "--color-smoke": "#808080",
    "--color-fog": "#999999",
    "--color-pale-mist": "#c6c6c6",
    "--color-dusk-violet": "#343755",
    "--color-warning": "#DE6F8E",
    "--color-code-keyword": "#B9A5E6",
    "--color-code-value": "#9CCDBB",
}


def root_vars():
    block = re.search(r":root\s*{(.*?)}", CSS, re.S).group(1)
    return {k: v.strip() for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block)}


def resolve(name, vars_):
    value = vars_[name]
    while value.startswith("var("):
        value = vars_[value[4:-1].strip()]
    return value


def luminance(hex_):
    rgb = [int(hex_.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_reference_palette_is_registered_verbatim():
    vars_ = root_vars()
    for name, hex_ in PALETTE.items():
        assert vars_[name] == hex_, name


def test_colors_are_only_defined_in_root_registry():
    body = re.sub(r":root\s*{.*?}", "", CSS, count=1, flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", body)
    # 컴포넌트 로컬 변수: 요소마다 JS가 넣는 위치·비율(--dx·--dy·--node-position·--guide-share)이거나 root 토큰을 가리키는 별칭이다.
    local = {"--dx", "--dy", "--node-position", "--node-accent", "--node-accent-soft", "--guide-share", "--guide-status-accent",
             "--guide-temp"}  # --guide-temp: JS가 학습 점수로 넣는 color-mix(--color-score-* 토큰만)
    used = set(re.findall(r"var\((--[\w-]+)\)", CSS)) - local
    assert used <= set(root_vars()), used - set(root_vars())
    # 상태 색 별칭은 root 색 토큰만 가리킨다(로컬 변수로 새 색을 만들지 않는다). 가이드 점은 이제 학습 온도라 별칭이 없을 수 있다.
    accents = re.findall(r"--guide-status-accent\s*:\s*([^;]+);", CSS)
    refs = [re.fullmatch(r"var\((--color-[\w-]+)\)", a.strip()) for a in accents]
    assert all(m and m.group(1) in root_vars() for m in refs), accents
    # 학습 온도 색은 :root 토큰 셋이며 어두운 바탕에서 그래픽 대비 3:1 이상(점·막대, 글자는 숫자로 따로 보인다)
    vars_ = root_vars()
    for name in ("--color-score-low", "--color-score-mid", "--color-score-high"):
        assert contrast(resolve(name, vars_), resolve("--bg", vars_)) >= 3, name


def test_text_contrast_and_dark_theme():
    vars_ = root_vars()
    for fg, bg in [
        ("--text", "--bg"), ("--muted", "--bg"), ("--link", "--bg"),
        ("--on-primary", "--primary"), ("--input-text", "--input-bg"),
        ("--graph-label", "--graph-bg"), ("--tok-string", "--code-bg"),
        ("--color-warning", "--bg"), ("--tok-keyword", "--code-bg"),
        ("--tok-number", "--code-bg"),
        ("--color-node-left", "--graph-bg"), ("--color-node-right", "--graph-bg"),
    ]:
        assert contrast(resolve(fg, vars_), resolve(bg, vars_)) >= 4.5, (fg, bg)
    assert re.search(r"color-scheme:\s*dark", CSS)
    assert re.search(r'main\[data-view="detail"\]', CSS)
    assert "--reading-width" in vars_
    assert "linear-gradient(135deg" in CSS and "radial-gradient(" in CSS


def test_local_pretendard_and_shape_rules():
    fonts = Path(__file__).resolve().parents[1] / "board" / "static" / "fonts"
    for weight in ("ExtraLight", "Regular", "Medium", "Bold"):
        path = fonts / f"Pretendard-{weight}.woff2"
        assert path.is_file() and path.stat().st_size > 100_000
        assert f"/static/fonts/{path.name}" in CSS
    assert (fonts / "OFL.txt").is_file()
    assert re.search(r"body\s*{[^}]*font:\s*200\s+13px/1\.88\s+var\(--font-prose\)", CSS)
    assert re.search(r"input, textarea\s*{[^}]*font:\s*200\s+13px/1\.5\s+var\(--font-prose\)", CSS)
    assert re.search(r"header nav a\s*{[^}]*border-radius:\s*2px", CSS)


def test_home_title_uses_local_bodoni_moda_sc():
    fonts = Path(__file__).resolve().parents[1] / "board" / "static" / "fonts"
    path = fonts / "BodoniModaSC-Latin.woff2"
    assert path.is_file() and path.read_bytes()[:4] == b"wOF2"
    assert (fonts / "BodoniModaSC-OFL.txt").is_file()
    assert re.search(r"@font-face\s*{[^}]*font-family:\s*'Bodoni Moda SC'[^}]*/static/fonts/BodoniModaSC-Latin\.woff2", CSS)
    assert root_vars()["--font-display"].startswith("'Bodoni Moda SC'")
    assert re.search(r"\.home-title\s*{[^}]*font-family:\s*var\(--font-display\)", CSS)


def test_header_gradient_is_opaque_at_top_and_transparent_at_bottom():
    vars_ = root_vars()
    assert vars_["--surface-header-top"] == "#000000FF"  # 상단 투명도 0
    assert vars_["--surface-header-mid"] == "#000000B2"
    assert re.search(r"header\s*{[^}]*background:\s*linear-gradient\(180deg, var\(--surface-header-top\) 0%, "
                     r"var\(--surface-header-mid\) 52%, transparent 100%\)", CSS)


def test_mobile_two_row_header_stays_opaque_behind_the_nav_row():
    # 720px 이하 헤더는 두 줄(브랜드 / 아이콘 nav, 높이 102px, nav 아래끝 약 90px = 88%)이다. 데스크톱 그라데이션(52%부터 옅어짐)을
    # 그대로 쓰면 스크롤된 히어로 제목이 아이콘 줄 뒤로 비쳐 읽기 어렵다(2026-12-15 시각 확인 결함). nav 줄까지는 불투명해야 한다.
    mobile = re.search(r"@media \(max-width: 720px\)\s*{(.*?)\n}", CSS, re.S).group(1)
    rule = re.search(r"(?m)^\s*header\s*{([^}]*)}", mobile)
    assert rule, "720px 이하 header 규칙 없음"
    grad = re.search(r"background:\s*linear-gradient\(180deg,([^;]*)\)\s*;", rule.group(1))
    assert grad, "720px 이하 header 배경 그라데이션 없음"
    stops = [s.strip() for s in grad.group(1).split(",")]
    opaque_until = max(int(s.split()[-1].rstrip("%")) for s in stops if s.startswith("var(--surface-header-top)"))
    assert opaque_until >= 88
    assert stops[-1] == "transparent 100%"  # 아래 끝은 데스크톱처럼 투명으로 이어진다


def test_guide_map_label_text_has_narrow_dark_backing_over_links():
    # 가이드 그래프 연결선이 레이블 글자를 지나가도 읽히게, 글자 폭만큼만 어두운 반투명 표면 토큰을 깐다(2026-12-15 시각 확인 결함).
    # 캡션 전체 카드가 아니라 텍스트 배경이고, 세로 여백은 0이라 배치(graph_layout LABEL 높이)를 바꾸지 않는다.
    rule = re.search(r"(?m)^\.guide-focus-map \.node \.label\s*{([^}]*)}", CSS)
    assert rule
    body = rule.group(1)
    assert re.search(r"background:\s*var\(--surface-translucent-overlay\)", body)
    assert re.search(r"width:\s*fit-content", body) and re.search(r"max-width:\s*100%", body)
    assert re.search(r"padding:\s*0 \d+px", body) and re.search(r"box-sizing:\s*border-box", body)
    # 기본·호버·포커스 모두 같은 규칙이 적용된다: 상태별 규칙이 배경을 지우지 않는다.
    assert not re.search(r"\.guide-focus-map[^{]*:(hover|focus-visible)[^{]*\.label\s*{[^}]*background", CSS)


def test_page_scroll_is_locked_only_on_home_graph():
    assert re.search(r'html:has\(main\[data-view="graph"\]\)\s*{[^}]*overflow:\s*hidden', CSS)
    assert re.search(r'main\[data-view="graph"\]\s*{[^}]*height:\s*calc\(100dvh - var\(--header-height\)\)', CSS)
    # 다른 화면의 스크롤을 막는 전역 규칙은 없다
    assert not re.search(r"(^|})\s*(html|body)\s*{[^}]*overflow(-y)?:\s*hidden", CSS)



def test_home_graph_layer_fills_viewport_behind_left_content_and_header():
    canvas = re.search(r"\.graph-canvas\s*{([^}]*)}", CSS).group(1)
    assert re.search(r"position:\s*fixed", canvas) and re.search(r"inset:\s*0", canvas)  # 화면 가장자리에서만 잘린다
    assert re.search(r"pointer-events:\s*none", canvas)  # 빈 곳은 클릭을 가로채지 않는다
    assert re.search(r"\.graph-canvas \.node\s*{[^}]*pointer-events:\s*auto", CSS)
    z = lambda sel: int(re.search(r"z-index:\s*(-?\d+)", re.search(r"(?m)^" + sel + r"\s*{([^}]*)}", CSS).group(1)).group(1))
    layer = z(r"\.graph-canvas")
    # 후광 < 그래프 층 < 왼쪽 콘텐츠·안내 < 헤더
    assert z(r"\.home-visual::before") < layer < z(r"\.home-left") < z("header")
    assert layer < z(r"\.graph-meta")
    visual = re.search(r"(?m)^\.home-visual\s*{([^}]*)}", CSS).group(1)
    assert "isolation" not in visual and "z-index" not in visual  # 자체 쌓임 맥락이 생기면 후광이 그래프를 덮는다


def test_graph_node_label_font_is_10px():
    rule = re.search(r"(?m)^\.node\s*{([^}]*)}", CSS).group(1)
    assert re.search(r"font:\s*400 10px/1\.5 var\(--font-ui\)", rule)
