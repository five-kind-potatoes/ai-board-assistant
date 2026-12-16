"""SQLAlchemy 모델 (테이블 정의).

과제 6의 게시글 구조를 관계형 테이블로 나눈 형태입니다.

posts ──< comments
posts ──< post_tags >── tags
posts ──< post_coins           (관련 코인 심볼)

SQLAlchemy를 쓰는 이유: 지금은 SQLite지만, 나중에 PostgreSQL로 옮길 때
DATABASE_URL만 바꾸면 되도록 하기 위해서입니다.
"""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


post_tags = Table(
    "post_tags",
    Base.metadata,
    Column("post_id", ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True)


class PostCoin(Base):
    __tablename__ = "post_coins"

    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)


class Post(Base):
    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)          # 피드에 보이는 한국어 요약
    body: Mapped[str] = mapped_column(Text)             # 번역·요약 본문 또는 사용자 글 본문
    author: Mapped[str] = mapped_column(String(30))     # 수집 글은 "collector"
    sentiment: Mapped[str] = mapped_column(String(10), default="neutral")  # bullish / bearish / neutral
    # 감성 값이 "어떻게 정해졌는가". sentiment만 보면 "아직 분류 전"과 "진짜 중립"이 둘 다 neutral이라 구분이 안 됩니다.
    #   pending: 수집됐지만 아직 LLM 분류 전 (sentiment는 임시로 neutral)
    #   llm:     LLM이 분류함 (sentiment_reason, sentiment_model, sentiment_at이 채워짐)
    #   user:    사용자가 글쓰기 화면에서 직접 고름. LLM이 다시 분류하지 않음
    #   failed:  LLM 분류를 여러 번 시도했지만 실패. 같은 글에 계속 호출하지 않도록 멈춤
    sentiment_status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    sentiment_reason: Mapped[str | None] = mapped_column(String(200))   # LLM이 준 한 줄 이유 (한국어)
    sentiment_model: Mapped[str | None] = mapped_column(String(60))     # 어느 모델이 분류했는가 (모델을 바꾸면 비교용)
    sentiment_at: Mapped[datetime | None] = mapped_column(DateTime)     # 분류한 시각 (KST)
    sentiment_attempts: Mapped[int] = mapped_column(Integer, default=0)  # 실패 횟수. 한도에 닿으면 failed
    reaction_bullish: Mapped[int] = mapped_column(Integer, default=0)
    reaction_bearish: Mapped[int] = mapped_column(Integer, default=0)
    is_ai_summary: Mapped[bool] = mapped_column(default=False)
    is_featured: Mapped[bool] = mapped_column(default=False)  # "지금 꼭 봐야 할 소식"
    source: Mapped[str | None] = mapped_column(String(100))
    source_url: Mapped[str | None] = mapped_column(String(500), unique=True)  # 수집 시 URL 기준 중복 제거
    original_lang: Mapped[str] = mapped_column(String(5), default="ko")
    # 수집 글의 원문(영어) 제목·발췌. LLM이 번역하면 title/summary/body는 한국어로 바뀌고, 원문은 여기 남습니다.
    # (사용자 글은 비어 있음)
    title_original: Mapped[str | None] = mapped_column(String(200))
    summary_original: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)

    tags: Mapped[list[Tag]] = relationship(secondary=post_tags, lazy="selectin")
    coins: Mapped[list[PostCoin]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    comments: Mapped[list["Comment"]] = relationship(
        back_populates="post", cascade="all, delete-orphan", lazy="selectin", order_by="Comment.created_at"
    )


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(30))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime)

    post: Mapped[Post] = relationship(back_populates="comments")
