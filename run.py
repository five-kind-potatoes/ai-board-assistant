"""
run.py - 청년정책 게시판 한 번에 실행

사용법
    python run.py            # 테이블 준비 → 비어 있으면 seed 넣기 → 서버 실행
    python run.py --reset    # board.db를 지우고 새로 만든 뒤 seed → 서버 실행 (스키마·seed 바뀌었을 때)
    python run.py --port 8000
    python run.py --no-browser  # 브라우저 자동 열기 끄기
접속: http://127.0.0.1:5000
"""
import argparse
import os
import threading
import webbrowser

import db
import seed
from app import app


def parse_args():
    """명령줄 옵션 읽기 (--reset, --port)"""
    parser = argparse.ArgumentParser(description="청년정책 게시판 실행")
    parser.add_argument("--reset", action="store_true", help="board.db 삭제 후 새로 생성 + seed")
    parser.add_argument("--port", type=int, default=5000, help="서버 포트 (기본 5000)")
    parser.add_argument("--no-browser", action="store_true", help="브라우저 자동 열기 끄기")
    return parser.parse_args()


def reset_db():
    """board.db와 남아 있는 저널 파일(-journal)을 지움. 다음 단계에서 새로 생성됨"""
    for path in (db.DB_PATH, db.DB_PATH + "-journal"):
        if os.path.exists(path):
            os.remove(path)
            print(f"삭제: {path}")


def main():
    """옵션에 따라 DB 준비 → 브라우저 열기 → Flask 서버 실행"""
    args = parse_args()
    if args.reset:
        reset_db()
    # 예전 board.db 칼럼 자동 추가는 app.py를 import할 때 이미 실행됨 (알림도 거기서 출력)
    # seed.main() 안에서 init_db()로 테이블을 만들고, 정책이 없을 때만 seed를 넣음
    seed.main()
    url = f"http://127.0.0.1:{args.port}"
    print(f"서버 시작: {url}")
    if not args.no_browser:
        # 서버가 뜰 시간을 1초 준 뒤 기본 브라우저로 메인 화면 열기
        threading.Timer(1.0, webbrowser.open, args=[url]).start()
    # use_reloader=False: debug 모드의 자동 재시작 때 위 준비 단계가 두 번 실행되는 것 방지
    app.run(debug=True, port=args.port, use_reloader=False)


if __name__ == "__main__":
    main()
