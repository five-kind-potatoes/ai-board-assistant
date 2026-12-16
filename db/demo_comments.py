"""시연용 데모 댓글 넣기 (Agent의 "댓글 요약", "운영자 보조" 시연용).

수집한 실제 뉴스에는 댓글이 없어서, 최근 BTC 글 2개에 데모 댓글을 넣습니다.
작성자는 모두 demo_로 시작해서 실제 사용자 댓글과 구분됩니다. 이미 넣었으면 다시 넣지 않습니다.

    docker compose exec web python -m db.demo_comments
    docker compose exec web python -m db.demo_comments --post-id 120   # 글을 직접 고를 때 (첫 번째 묶음만)

1번 글: 찬반이 갈리고 감정이 섞인 댓글 8개 (요약 + 논쟁 판단용)
2번 글: 차분한 댓글 3개 (논쟁이 "없다"고 답해야 하는 경우)
"""
import argparse
from datetime import timedelta

from sqlalchemy import select

from db.models import Comment, Post, PostCoin
from db.session import SessionLocal, init_engine

HEATED = [
    ("demo_hodler", "ETF 자금이 계속 들어오는 걸 보면 바닥은 확인한 것 같습니다. 저는 계속 들고 갑니다."),
    ("demo_bear", "유입 규모가 지난달 유출에 비하면 아직 작아요. 한두 번 유입으로 추세 전환이라고 보기엔 이릅니다."),
    ("demo_hodler", "매번 이르다고만 하시는데, 그럼 언제가 확인된 시점인가요? 기다리다 다 놓칩니다."),
    ("demo_trader", "둘 다 일리 있어요. 다만 거래소 입금량이 같이 늘고 있어서 단기 매도 물량은 조심해야 할 듯."),
    ("demo_bear", "놓치는 게 무서우면 분할로 들어가면 됩니다. 몰빵 권유하는 분위기는 좀 위험해 보이네요."),
    ("demo_hodler", "누가 몰빵하라고 했나요? 말 바꾸지 마세요. 근거 없이 공포만 퍼뜨리는 게 더 문제죠."),
    ("demo_mod_watch", "서로 비난은 자제해 주세요. 근거가 되는 데이터나 기사 링크를 같이 붙이면 좋겠습니다."),
    ("demo_newbie", "초보라 궁금한데, ETF 유입이 가격에 반영되기까지 보통 얼마나 걸리나요?"),
]
CALM = [
    ("demo_reader", "요약 감사합니다. 원문 링크도 같이 확인해 봤어요."),
    ("demo_trader", "이번 주 발표 일정이 많아서 변동성은 조금 더 지켜봐야 할 것 같네요."),
    ("demo_newbie", "용어 설명이 있어서 이해하기 쉬웠습니다."),
]


def _recent_btc_posts(s, n: int) -> list[Post]:
    stmt = (select(Post).where(Post.coins.any(PostCoin.symbol == "BTC"))
            .order_by(Post.created_at.desc()).limit(n))
    return list(s.scalars(stmt))


def insert_demo_comments(post_id: int | None = None) -> dict:
    with SessionLocal() as s:
        if s.scalar(select(Comment.id).where(Comment.author.like("demo\\_%", escape="\\")).limit(1)):
            return {"inserted": 0, "note": "이미 데모 댓글이 있습니다."}
        if post_id:
            post = s.get(Post, post_id)
            targets = [post] if post else []
        else:
            targets = _recent_btc_posts(s, 2)
        if not targets:
            return {"inserted": 0, "note": "댓글을 넣을 글이 없습니다."}
        inserted = {}
        for post, comments in zip(targets, (HEATED, CALM)):
            for i, (author, body) in enumerate(comments, start=1):
                s.add(Comment(post_id=post.id, author=author, body=body,
                              created_at=post.created_at + timedelta(minutes=7 * i)))
            inserted[post.id] = len(comments)
        s.commit()
    return {"inserted": sum(inserted.values()), "posts": inserted}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="시연용 데모 댓글을 넣습니다.")
    parser.add_argument("--post-id", type=int)
    opts = parser.parse_args(argv)
    init_engine()
    print(insert_demo_comments(opts.post_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
