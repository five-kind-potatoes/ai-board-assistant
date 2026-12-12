"""감자밭 협업 AI 매니저 — Flask 앱.

기능별 코드는 routes/ 폴더에 있어요.
  pages.py       화면(HTML)
  project.py     프로젝트 정보, 팀원
  records.py     개인 기록 (에너지, 한마디, 할 일)
  core_times.py  코어타임
  posts.py       회고 게시판 (글, 댓글)
  sprints.py     스프린트 (목표, 기간, 역할, 팀 회고, Try)
"""
from dotenv import load_dotenv

load_dotenv()  # 다른 모듈이 환경 변수를 읽기 전에 .env부터 불러와요

from flask import Flask  # noqa: E402

from db import init_db  # noqa: E402
from routes import ALL_BLUEPRINTS  # noqa: E402

app = Flask(__name__)
app.json.ensure_ascii = False

for blueprint in ALL_BLUEPRINTS:
    app.register_blueprint(blueprint)

init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5001)
