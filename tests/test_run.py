"""로컬 서버 실행 진입점."""
from pathlib import Path
import runpy


def test_run_loads_project_env_then_starts_local_server(monkeypatch):
    import board
    import dotenv

    root = Path(__file__).resolve().parents[1]
    events = []

    def load_env(path):
        events.append(("env", Path(path)))

    class FakeApp:
        def run(self, **kwargs):
            events.append(("run", kwargs))

    def make_app():
        events.append(("app", None))
        return FakeApp()

    monkeypatch.setattr(dotenv, "load_dotenv", load_env)
    monkeypatch.setattr(board, "create_app", make_app)
    monkeypatch.chdir(root.parent)  # 다른 디렉터리에서 실행해도 프로젝트 .env를 쓴다.
    runpy.run_path(str(root / "run.py"), run_name="__main__")

    assert events == [
        ("env", root / ".env"),
        ("app", None),
        ("run", {"host": "127.0.0.1", "port": 5001, "use_reloader": False}),
    ]
