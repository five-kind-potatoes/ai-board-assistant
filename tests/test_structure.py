"""책임별 파일 분리 규칙(.agent/AGENTS.md)이 되돌아가지 않게 막는 구조 검사."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "board"
JS = BOARD / "static" / "js"

API_MODULES = ["posts_api.py", "uploads_api.py", "rag_api.py", "graph_api.py", "study_api.py"]
LOWER_MODULES = ["posts_store.py", "posts_validation.py", "rendering.py", "image_store.py",
                 "rag_documents.py", "rag_index.py", "rag_answer.py", "graph_links.py",
                 "study.py", "study_store.py", "sections.py", "posts_service.py"]


def imported_modules(path):
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add("." * node.level + (node.module or ""))
    return names


def test_expected_backend_modules_exist_and_old_mixed_modules_are_gone():
    for name in API_MODULES + LOWER_MODULES:
        assert (BOARD / name).is_file(), name
    assert not (BOARD / "posts.py").exists() and not (BOARD / "uploads.py").exists()


def test_api_modules_do_not_touch_mongo_or_markdown_directly():
    for name in API_MODULES:
        mods = imported_modules(BOARD / name)
        assert not mods & {"pymongo", "bson", "markdown_it"}, (name, mods)
        source = (BOARD / name).read_text()
        assert "MongoClient" not in source and ".find(" not in source and "_collection" not in source, name


def test_lower_modules_do_not_depend_on_flask():
    for name in LOWER_MODULES:
        mods = imported_modules(BOARD / name)
        assert not mods & {"flask", "werkzeug"}, (name, mods)
        assert not any(m.endswith("_api") for m in mods), (name, mods)


def test_post_http_api_uses_shared_post_service_boundary():
    # 향후 MCP 도구가 같은 검증·저장·RAG 갱신을 재사용하도록 HTTP 라우트는 posts_service를 거친다.
    mods = imported_modules(BOARD / "posts_api.py")
    assert ".posts_service" in mods, mods
    assert "post_changed" not in (BOARD / "posts_api.py").read_text().split("def create_post")[1].split("def delete_post")[0]


def test_syntax_highlighting_lives_in_rendering_only():
    for path in BOARD.glob("*.py"):
        if path.name != "rendering.py":
            assert "pygments" not in imported_modules(path), path.name


def test_rendering_and_validation_do_not_touch_storage():
    for name in ("rendering.py", "posts_validation.py"):
        mods = imported_modules(BOARD / name)
        assert not mods & {"pymongo", "bson", ".posts_store", ".image_store"}, (name, mods)


# --- 프런트엔드 ---

JS_MODULES = ["main.js", "view.js", "dom.js", "api.js", "graph.js", "posts.js", "editor.js", "mermaid.js", "math.js",
              "assistant.js", "graph_layout.js", "guide.js", "concept.js"]  # ask.js(#/ask)는 2026-12-16 제거


def js_imports(name):
    return set(re.findall(r'^import .* from "\./([\w-]+\.js)";$', (JS / name).read_text(), re.M))


def test_frontend_is_split_into_es_modules():
    assert not (BOARD / "static" / "app.js").exists()
    for name in JS_MODULES:
        assert (JS / name).is_file(), name
    html = (BOARD / "static" / "index.html").read_text()
    assert '<script type="module" src="/static/js/main.js"></script>' in html


def test_frontend_responsibilities_stay_in_their_module():
    for name in JS_MODULES:
        source = (JS / name).read_text()
        if name != "api.js":
            assert "fetch(" not in source, f"{name}: HTTP 호출은 api.js에서만"
        if name != "mermaid.js":
            assert not re.search(r"mermaid\.min\.js|globalThis\.mermaid|\bmermaid\.(initialize|render|run)\(", source), \
                f"{name}: Mermaid는 mermaid.js에서만"
        if name != "posts.js":
            assert "innerHTML" not in source, f"{name}: innerHTML은 서버가 렌더링한 body_html(posts.js)에만"
        if name != "main.js":
            assert "addEventListener(\"hashchange\"" not in source, f"{name}: 화면 라우팅은 main.js에서만"


def test_frontend_modules_have_no_import_cycles():
    graph = {name: js_imports(name) for name in JS_MODULES}

    def visit(node, stack):
        assert node not in stack, " -> ".join(stack + [node])
        for nxt in graph.get(node, ()):
            visit(nxt, stack + [node])

    for name in JS_MODULES:
        visit(name, [])
    # 하위 공용 모듈은 화면 모듈을 가져오지 않는다.
    for low in ("dom.js", "api.js", "view.js"):
        assert graph[low] <= {"dom.js"}, (low, graph[low])


def test_header_menu_has_guide_and_no_settings_link():
    # 학습 목적·관심사 설정 화면은 없앴다(2026-12-16 사용자 확정).
    html = (BOARD / "static" / "index.html").read_text()
    assert re.search(r'<a href="#/assistant" aria-label="학습 가이드">', html)
    assert "#/settings" not in html and not (JS / "settings.js").exists()
