"""RAG 1단계: 게시글 하나를 "문서(Document)" 하나로 바꿉니다.

문서는 이후 단계에서 자르고(2단계), 임베딩하고(3단계), 검색하는(4단계) 단위입니다.
문서는 두 부분으로 나뉩니다.

- text:     임베딩 모델과 LLM이 읽는 글자. "의미 검색"과 "답변 근거"에 쓰입니다.
            DB 칸(코인, 태그, 출처, 날짜)에만 있던 정보도 여기에 글자로 꺼내 씁니다.
            글자로 안 꺼내면 임베딩이 그 정보를 모릅니다.
- metadata: Chroma가 벡터 옆에 그대로 저장하는 값. 임베딩되지 않습니다.
            "정확한 필터"(코인, 날짜)와 "인용"(게시글 ID, 제목)에 쓰입니다.
            Chroma는 str / int / float / bool 값만 받으므로 리스트는 펼쳐서 넣습니다.

입력은 ORM 객체가 아니라 db.repository.post_to_dict()의 결과(dict)입니다.
그래서 이 모듈은 DB 세션 없이도 돌아가고, 테스트에서 dict만 만들어 넣으면 됩니다.

결과 text 예시:

    제목: 이더리움 현물 ETF도 이틀 연속 유입
    코인: ETH(이더리움, Ethereum)
    태그: ETF, 기관
    출처: Example News (더미) | 작성일: 2026-12-11 13:10

    본문:
    미국 이더리움 현물 ETF에 이틀 연속 자금이 들어왔다. ...

    댓글 (사용자 의견, 사실 확인 안 됨):
    - student02: 유입 규모가 줄어든 건 확인해봐야 할 듯.
"""
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from rag.aliases import coin_label, normalize_coin

# 아래 text 형식을 바꾸면 이 숫자를 올립니다. 메타데이터에 같이 저장되므로,
# 나중에 "옛 형식으로 만든 벡터"를 찾아 다시 색인할 수 있습니다.
DOC_FORMAT_VERSION = 1

# 섹션 라벨. 2단계 청킹도 같은 라벨을 써서 chunk 텍스트를 만듭니다.
BODY_LABEL = "본문:"
COMMENTS_LABEL = "댓글 (사용자 의견, 사실 확인 안 됨):"

# 화면에 안 보이는 문자들 (zero-width, 글자 방향 제어 등).
# - 사람 눈에 안 보이게 지시문을 숨기는 프롬프트 인젝션 수법에 쓰입니다.
# - 단어 사이에 끼면 같은 단어도 다르게 임베딩됩니다.
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


@dataclass(frozen=True)
class Document:
    doc_id: str                # "post-12". 같은 글은 항상 같은 ID → 재색인 때 덮어쓰기(upsert)
    post_id: int               # 인용할 게시글 번호
    title: str                 # 인용할 게시글 제목
    text: str                  # 임베딩 + LLM이 읽는 내용 (아래 세 부분을 합친 전체)
    metadata: dict = field(default_factory=dict)  # Chroma에 저장할 필터/인용 값
    content_hash: str = ""     # text의 sha256. 내용이 바뀌었는지, 중복인지 판단용
    # 2단계(청킹)가 쓰는 부분별 원재료. text를 다시 "제목:" "댓글" 라벨로 쪼개 읽으면
    # 기사 본문에 "댓글 (사용자 의견...)" 같은 줄을 넣어 경계를 속일 수 있어서, 처음부터 따로 들고 다님.
    header: str = ""           # 제목/코인/태그/출처 줄들
    body: str = ""             # 본문 (요약 중복 제거 후)
    comments: tuple[str, ...] = ()  # "- 작성자: 내용" 한 줄씩


def sha256(text: str) -> str:
    """텍스트의 지문(해시). 글자가 하나라도 바뀌면 값이 완전히 달라집니다."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def clean_text(value: str | None) -> str:
    """문서에 넣기 전에 글자를 정리합니다.

    1) NFKC 정규화: 전각 "ＥＴＨ" → "ETH". 그래야 별칭 매칭과 임베딩이 같아집니다.
    2) 안 보이는 문자와 제어 문자 제거 (줄바꿈은 유지).
    3) 줄 안의 연속 공백은 하나로, 빈 줄은 삭제.
    """
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value)                        # 1)
    text = _INVISIBLE.sub("", text)                                    # 2) 안 보이는 문자
    text = "".join(ch for ch in text if ch == "\n" or unicodedata.category(ch)[0] != "C")  # 2) 제어 문자
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]          # 3)
    return "\n".join(line for line in lines if line)


def _squash(text: str) -> str:
    """비교용 키: 공백과 문장부호를 모두 뺀 소문자. 띄어쓰기 차이를 무시하고 겹침을 찾습니다."""
    return re.sub(r"[\W_]+", "", text).lower()


def _main_text(summary: str, body: str) -> str:
    """요약과 본문을 고르되, 같은 문장이 두 번 들어가지 않게 합니다.

    우리 데이터는 수집 글이 "본문 = 요약 + 추가 내용", 사용자 글이 "본문 = 요약"입니다.
    둘 다 넣으면 같은 문장이 두 번 들어가서
    (a) 토큰이 낭비되고, (b) 2단계에서 같은 내용의 chunk가 생겨 top-k 자리를 한 글이 독차지합니다.
    """
    if not body:
        return summary                                   # 본문이 없으면 요약만
    if not summary or _squash(summary) in _squash(body):
        return body                                      # 요약이 본문 안에 있으면 본문만
    return f"요약: {summary}\n{body}"                    # 내용이 다를 때만 둘 다


def _normalize_coins(symbols: list[str]) -> list[str]:
    """["eth", "이더리움", "BTC", "ETH"] → ["ETH", "BTC"] (정규화 + 중복 제거, 순서 유지)."""
    result: list[str] = []
    for raw in symbols:
        symbol = normalize_coin(raw) or raw.strip().upper()   # 모르는 코인은 대문자 기호 그대로
        if symbol and symbol not in result:
            result.append(symbol)
    return result


def _build_metadata(post: dict, coins: list[str], tags: list[str], created: datetime) -> dict:
    """Chroma에 저장할 메타데이터 (값은 str / int / float / bool만).

    리스트(코인)는 두 가지로 펼칩니다.
    - "BTC,ETH" 문자열: 화면 표시와 인용용
    - coin_BTC=True 플래그: 필터용. where={"coin_ETH": True}처럼 "정확히 같음"으로 거릅니다.
      문자열 부분 검색으로 하면 "ETH"가 "ETHW" 안에서도 잡힙니다.
    날짜는 정수(created_ymd=20261211)로도 넣습니다. Chroma는 문자열 날짜를 크기 비교($gte)하지 못합니다.
    """
    meta = {
        # --- 인용: 어느 글인지 ---
        "post_id": int(post["id"]),
        "title": clean_text(post["title"]),
        "author": post.get("author") or "",
        "source": post.get("source") or "",
        # --- 필터와 표시 ---
        "sentiment": post.get("sentiment") or "neutral",
        "created_at": created.isoformat(timespec="minutes"),   # 표시용, KST 기준
        "created_ymd": int(created.strftime("%Y%m%d")),        # 날짜 범위 필터용 정수
        "coins": ",".join(coins),
        "tags": ",".join(tags),
        "comment_count": len(post.get("comments") or []),
        "doc_format": DOC_FORMAT_VERSION,
    }
    for symbol in coins:
        meta[f"coin_{symbol}"] = True                           # 코인 필터용 플래그
    return meta


def post_to_document(post: dict, include_comments: bool = True) -> Document:
    """게시글 하나(post_to_dict 결과)를 Document 하나로 바꿉니다. 1단계의 핵심 함수입니다."""
    # ① 재료 정리: 글자 정리, 코인 정규화, 요약/본문 중복 제거
    title = clean_text(post["title"])
    coins = _normalize_coins(post.get("coins") or [])
    tags = [t for t in (clean_text(t) for t in post.get("tags") or []) if t]
    created = datetime.fromisoformat(post["created_at"])
    main = _main_text(clean_text(post.get("summary")), clean_text(post.get("body")))

    # ② 헤더: DB 칸에만 있던 정보를 글자로 꺼냄 → 임베딩이 이 정보도 "읽게" 됨
    header = [f"제목: {title}"]
    if coins:
        # 기호 + 한글 + 영문을 다 씀 → "ETH"로 물어도 "이더리움"으로 물어도 검색에 잡힘
        header.append("코인: " + ", ".join(coin_label(c) for c in coins))
    if tags:
        header.append("태그: " + ", ".join(tags))
    origin = post.get("source") or f"사용자 글 ({post.get('author') or '익명'})"
    header.append(f"출처: {clean_text(origin)} | 작성일: {created:%Y-%m-%d %H:%M}")

    header_text = "\n".join(header)
    parts = [header_text, BODY_LABEL + "\n" + main]

    # ③ 댓글: 넣되 "의견"이라고 라벨을 붙임 → 5단계 프롬프트에서 사실처럼 말하지 않게 지시할 근거
    lines: list[str] = []
    if include_comments:
        lines = [f"- {clean_text(c['author'])}: {clean_text(c['body'])}"
                 for c in post.get("comments") or [] if clean_text(c["body"])]
    if lines:
        parts.append(COMMENTS_LABEL + "\n" + "\n".join(lines))

    # ④ 하나의 텍스트로 합치고, 메타데이터와 해시를 붙여 Document로 묶음
    text = "\n\n".join(parts)
    return Document(
        doc_id=f"post-{post['id']}",
        post_id=int(post["id"]),
        title=title,
        text=text,
        metadata=_build_metadata(post, coins, tags, created),
        content_hash=sha256(text),
        header=header_text,
        body=main,
        comments=tuple(lines),
    )


def load_documents_from_db(include_comments: bool = True) -> list[Document]:
    """DB의 모든 글 → Document 목록. 먼저 db.session.init_engine()(앱 생성)이 필요합니다."""
    from db.repository import list_posts, post_to_dict  # 함수 안에서 import: 이 모듈을 DB 없이도 쓸 수 있게

    return [post_to_document(post_to_dict(p), include_comments) for p in list_posts()]
