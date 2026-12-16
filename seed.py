"""
seed.py - 샘플 청년정책·댓글을 board.db에 넣는 스크립트

실행: python seed.py
- 테이블이 없으면 init_db()로 먼저 만듦
- posts에 글이 하나라도 있으면 넣지 않음 (중복 방지)
- 다시 넣고 싶으면 board.db 삭제 후 재실행
※ 금액·조건은 예시용임. 실제 신청 전에는 apply_url 공식 사이트에서 최신 공고 확인 필요
"""
import json
import os

import db

SEED_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed.json")


def main():
    db.init_db()  # 테이블 생성 (이미 있으면 건너뜀)

    # 이미 데이터가 있으면 종료 → 여러 번 실행해도 중복으로 안 들어감
    conn = db.get_conn()
    count = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    conn.close()
    if count > 0:
        print(f"이미 정책 {count}건이 있어 seed 생략함")
        return

    with open(SEED_PATH, encoding="utf-8") as f:
        data = json.load(f)

    # 정책 글 넣기. 댓글 연결을 위해 seed 순서(index) → 실제 DB id를 기록해 둠
    ids = []
    for post in data["posts"]:
        ids.append(db.add_post(post))

    # 댓글 넣기. post_index는 seed.json posts 배열의 순번 (0부터)
    for c in data["comments"]:
        db.add_comment(ids[c["post_index"]], c["author"], c["content"])

    print(f"정책 {len(ids)}건, 댓글 {len(data['comments'])}건 넣음")


if __name__ == "__main__":
    main()
