"""감자밭 협업 AI 매니저 — Flask 앱.

코드는 세 층으로 나뉘어 있어요.
  routes/        요청과 응답 (입력 검사, JSON 응답). 화면 주소도 여기에 있어요
  services/      여러 단계의 규칙 (예: 글을 지우면 댓글도 지운다)
  repositories/  DB 접근 (MongoDB 쿼리는 여기에만 있어요)
"""
from dotenv import load_dotenv

load_dotenv()  # 다른 모듈이 환경 변수를 읽기 전에 .env부터 불러와요

from flask import Flask  # noqa: E402

from auth import init_auth  # noqa: E402
from commands import register_commands  # noqa: E402
from db import init_db  # noqa: E402
from routes import ALL_BLUEPRINTS  # noqa: E402

app = Flask(__name__)
app.json.ensure_ascii = False
init_auth(app)  # 구글 로그인, 세션, 로그인 검사

for blueprint in ALL_BLUEPRINTS:
    app.register_blueprint(blueprint)

register_commands(app)
init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5001)
