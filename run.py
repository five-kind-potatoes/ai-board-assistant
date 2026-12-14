"""로컬 게시판 실행: .venv/bin/python run.py"""
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

from board import create_app  # .env를 읽은 다음 앱 설정을 만든다.

if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5001, use_reloader=False)
