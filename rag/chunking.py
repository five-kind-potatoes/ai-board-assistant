"""RAG 2단계: Document 하나를 검색 단위인 chunk 여러 개로 자릅니다.

왜 자르나
---------
임베딩은 텍스트 전체를 벡터 "하나"로 요약합니다. 긴 글에 주제가 여러 개 섞이면
그 벡터는 여러 주제의 평균이 되어 어느 질문과도 애매하게만 가까워집니다(희석).
또 임베딩 모델은 입력 토큰 수 상한이 있고, 5단계에서 LLM에 근거로 넣을 때도
글 전체보다 관련 부분만 넣는 편이 짧고 정확합니다.

반대로 너무 잘게 자르면 한 chunk에 맥락이 부족해집니다("이번 결정으로" → 무슨 결정?).
그래서 J와 합의한 규칙은 이렇습니다.

1. 본문이 상한(max_chars) 이하이면 자르지 않고 chunk 1개.
2. 상한을 넘으면 "문장 경계"에서 자르고, 앞 chunk의 마지막 문장을 다음 chunk 앞에
   한 번 더 넣는다(겹침, overlap). 경계에 걸친 내용이 끊기지 않게 하기 위해서.
3. 댓글은 본문과 다른 chunk. 의견(댓글)과 사실(본문)이 한 벡터에 섞이지 않게 하고,
   댓글이 길어도 본문 검색을 방해하지 않게 하기 위해서.
4. 모든 chunk 앞에 헤더(제목/코인/태그/출처)를 반복. 잘린 조각만 봐도 어느 글의
   무슨 이야기인지 알 수 있게 하기 위해서. 상한은 헤더를 뺀 내용 길이에만 적용합니다.
"""
import re
from dataclasses import dataclass, field

from rag.documents import BODY_LABEL, COMMENTS_LABEL, Document, sha256

# 내용(헤더 제외) 최대 글자 수. 근거:
# - 더미 글 본문은 최대 약 170자, 댓글 묶음도 수백 자 이하 → 더미는 전부 chunk 1개(규칙 1). 실제 뉴스는 더 길어 여러 chunk가 된다.
# - 한국어 뉴스 문장은 보통 40~80자라서 500자는 대략 5~8문장, 한 문단(한 주제) 정도.
# - 한국어는 대략 1글자 ≈ 1토큰 안팎이라 헤더(약 100자)를 더해도 600토큰 정도로,
#   임베딩 모델 입력 상한(2,048토큰)보다 훨씬 작습니다.
# 실제 수집 글로 검색 품질을 보며 조정할 값입니다 (4단계 임계값과 함께 튜닝).
DEFAULT_MAX_CHARS = 500

# 문장 끝: 마침표/물음표/느낌표(+닫는 따옴표·괄호) 뒤에 공백이 오는 곳, 또는 줄바꿈.
# "1.5%"처럼 마침표 뒤에 공백이 없으면 자르지 않습니다.
_SENTENCE_END = re.compile(r"(?<=[.!?。…])[\"'”’)\]]*\s+|\n+")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str      # "post-3#body-0", "post-3#comments-0": 같은 내용이면 항상 같은 ID
    doc_id: str        # 원래 문서 "post-3"
    post_id: int       # 인용용 게시글 번호
    kind: str          # "body" | "comments"
    index: int         # 같은 kind 안에서 몇 번째 조각인지 (0부터)
    text: str          # 헤더 + 라벨 + 내용. 이 글자가 그대로 임베딩됩니다
    metadata: dict = field(default_factory=dict)
    content_hash: str = ""


def split_sentences(text: str) -> list[str]:
    """본문을 문장 목록으로 나눕니다. 빈 문장은 버립니다."""
    return [s.strip() for s in _SENTENCE_END.split(text) if s and s.strip()]


def _hard_split(sentence: str, max_chars: int) -> list[str]:
    """상한보다 긴 "문장 하나"를 공백 기준으로 자릅니다 (최후의 수단).

    마침표 없이 길게 이어진 글(예: 목록, 붙여 넣은 표)에서만 일어납니다.
    공백도 없으면 글자 수로 그냥 자릅니다.
    """
    pieces: list[str] = []
    current = ""
    for word in sentence.split(" "):
        while len(word) > max_chars:                     # 공백 없는 아주 긴 덩어리
            if current:
                pieces.append(current)
                current = ""
            pieces.append(word[:max_chars])
            word = word[max_chars:]
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars and current:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def pack_sentences(sentences: list[str], max_chars: int, overlap: int = 1) -> list[str]:
    """문장들을 상한 안에서 최대한 채워 묶습니다. 묶음 사이에 overlap개 문장을 겹칩니다.

    예) 문장 A B C D E, 상한에 3문장씩 들어간다면 → [A B C], [C D E]
        (C가 두 번: 경계에 걸친 맥락 보존)
    겹친 문장 + 새 문장이 상한을 넘으면 그때만 겹침을 포기합니다.
    그래서 모든 chunk에는 앞 chunk에 없던 새 문장이 반드시 1개 이상 들어갑니다
    (앞 chunk와 똑같은 chunk가 생기지 않음).
    """
    # 상한보다 긴 문장은 먼저 쪼개 둡니다.
    units: list[str] = []
    for s in sentences:
        units.extend(_hard_split(s, max_chars) if len(s) > max_chars else [s])

    chunks: list[list[str]] = []
    current: list[str] = []
    for unit in units:
        if current and len(" ".join(current + [unit])) > max_chars:
            chunks.append(current)
            # ① 다음 chunk를 앞 chunk의 마지막 overlap개 문장으로 시작
            current = current[-overlap:] if overlap else []
            # ② 겹친 문장 + 새 문장이 상한을 넘으면 겹침을 버림 (새 내용이 반드시 들어가야 함)
            if current and len(" ".join(current + [unit])) > max_chars:
                current = []
        current.append(unit)                             # ③ 넘칠 때마다 비우므로 current엔 항상 새 문장이 1개 이상
    if current:
        chunks.append(current)
    return [" ".join(c) for c in chunks]


def _pack_lines(lines: list[str], max_chars: int) -> list[str]:
    """댓글 줄들을 상한 안에서 묶습니다. 댓글끼리는 서로 독립이라 겹침이 없습니다."""
    groups: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if len(line) > max_chars:                        # 아주 긴 댓글 하나는 잘라서 따로
            if current:
                groups.append(current)
                current = []
            groups.extend([piece] for piece in _hard_split(line, max_chars))
            continue
        if current and len("\n".join(current + [line])) > max_chars:
            groups.append(current)
            current = []
        current.append(line)
    if current:
        groups.append(current)
    return ["\n".join(g) for g in groups]


def _make_chunk(doc: Document, kind: str, index: int, label: str, content: str) -> Chunk:
    """헤더 + 라벨 + 내용으로 chunk 하나를 만듭니다. 메타데이터는 문서 것을 물려받습니다."""
    text = f"{doc.header}\n\n{label}\n{content}" if content else doc.header
    metadata = {
        **doc.metadata,                     # post_id, title, coin_ETH ... 그대로 → 필터와 인용 가능
        "doc_id": doc.doc_id,
        "chunk_kind": kind,
        "chunk_index": index,
    }
    return Chunk(
        chunk_id=f"{doc.doc_id}#{kind}-{index}",
        doc_id=doc.doc_id,
        post_id=doc.post_id,
        kind=kind,
        index=index,
        text=text,
        metadata=metadata,
        content_hash=sha256(text),
    )


def chunk_document(doc: Document, max_chars: int = DEFAULT_MAX_CHARS, overlap: int = 1) -> list[Chunk]:
    """Document 하나 → Chunk 목록. 2단계의 핵심 함수입니다."""
    if max_chars < 50:
        raise ValueError("max_chars는 50 이상이어야 합니다.")
    chunks: list[Chunk] = []

    # ① 본문: 상한 이하면 통째로 1개(규칙 1), 넘으면 문장 단위로 묶기(규칙 2)
    if doc.body:
        if len(doc.body) <= max_chars:
            pieces = [doc.body]
        else:
            pieces = pack_sentences(split_sentences(doc.body), max_chars, overlap)
        chunks += [_make_chunk(doc, "body", i, BODY_LABEL, p) for i, p in enumerate(pieces)]

    # ② 댓글: 본문과 별도 chunk (규칙 3)
    if doc.comments:
        pieces = _pack_lines(list(doc.comments), max_chars)
        chunks += [_make_chunk(doc, "comments", i, COMMENTS_LABEL, p) for i, p in enumerate(pieces)]

    # ③ 본문도 댓글도 없으면 헤더만으로 1개. 제목·태그로라도 검색되게 (글이 색인에서 사라지지 않게)
    if not chunks:
        chunks.append(_make_chunk(doc, "body", 0, BODY_LABEL, ""))
    return chunks


def chunk_documents(docs: list[Document], max_chars: int = DEFAULT_MAX_CHARS, overlap: int = 1) -> list[Chunk]:
    """여러 문서를 한 번에 자릅니다."""
    return [c for d in docs for c in chunk_document(d, max_chars, overlap)]
