"""RAG 3단계 (2/2): chunk를 벡터로 만들어 Chroma에 저장 = "색인(indexing)".

색인이 하는 일: 검색에 쓸 글을 미리 벡터로 바꿔 검색용 저장소(Chroma)에 넣어 둡니다.
질문이 올 때마다 모든 글을 임베딩하면 느리고 API 한도가 바닥나기 때문에, 미리 한 번만 합니다.

Chroma에 저장되는 것 (chunk 하나당 한 줄):
    id        "post-3#body-0"
    embedding [0.012, -0.034, ...]  768개 숫자  ← 임베딩 API가 만든 값
    document  chunk 텍스트 (검색 결과로 돌려줄 원문)
    metadata  post_id, title, coin_ETH, created_ymd, content_hash, embedding_model ...
※ "유사도 점수"는 저장되지 않습니다. 점수는 질문이 올 때마다 질문 벡터와 저장된 벡터를
  비교해서 그때 계산됩니다 (4단계).

증분 색인: 매번 전부 다시 만들지 않고, 달라진 것만 처리합니다.
    DB에서 만든 chunk 목록  vs  Chroma에 이미 있는 목록  (id와 content_hash 비교)
      새 id / 해시가 다름 → 임베딩 + upsert        (API 호출)
      해시가 같음         → 건너뜀                  (API 호출 0)
      Chroma에만 있음     → 삭제 (지운 글, chunk 개수가 줄어든 글)

실행:  python -m rag.index            증분 색인
       python -m rag.index --full     컬렉션을 지우고 처음부터 (모델/차원을 바꿨을 때)
       python -m rag.index --fake     API 없이 가짜 임베딩으로 연습 (키 불필요)
"""
import argparse
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Callable

from rag.chunking import Chunk, chunk_documents
from rag.documents import DOC_FORMAT_VERSION, load_documents_from_db
from rag.embedding import DEFAULT_DIM, DEFAULT_MODEL, Embedder, EmbeddingError, FakeEmbedder, GeminiEmbedder

logger = logging.getLogger(__name__)


class IndexMismatchError(Exception):
    """저장된 컬렉션이 현재 임베딩 설정(모델, 차원, 문서 형식)과 다를 때. 섞으면 검색이 조용히 틀려집니다."""


# ---------- 설정 (.env / 환경 변수) ----------

def chroma_path() -> str:
    return os.getenv("CHROMA_PATH", "chroma/")


def embed_batch_size() -> int:
    return int(os.getenv("EMBED_BATCH_SIZE", "20"))


def embed_min_interval() -> float:
    """요청 사이 최소 간격(초). 무료 분당 한도를 넘지 않게 속도를 조절합니다. 한도 숫자는 AI Studio에서 확인."""
    return float(os.getenv("EMBED_MIN_INTERVAL_SEC", "1.0"))


# ---------- 컬렉션 ----------

def collection_name(model_id: str, dim: int) -> str:
    """컬렉션 이름에 모델과 차원을 넣습니다 → 다른 모델의 벡터가 같은 컬렉션에 섞일 수 없습니다.

    Chroma 이름 규칙(영문/숫자/._- 만)에 맞게 다른 글자는 '-'로 바꿉니다.
    예: posts__gemini-embedding-2__768
    """
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", model_id)
    return f"posts__{safe}__{dim}"


def open_collection(client, embedder: Embedder, full: bool = False):
    """컬렉션을 열거나 만듭니다. 이미 있으면 모델/차원/문서 형식이 지금 설정과 같은지 확인합니다.

    - embedding_function=None: Chroma의 자동 임베딩을 끕니다. 벡터는 우리가 직접 넣습니다.
    - space=cosine: 거리 = 1 - 코사인 유사도. 기본값은 l2이고 만든 뒤에는 바꿀 수 없습니다.
    """
    name = collection_name(embedder.model_id, embedder.dim)
    meta = {"embedding_model": embedder.model_id, "dim": embedder.dim, "doc_format": DOC_FORMAT_VERSION}

    if full:
        try:
            client.delete_collection(name)
        except Exception:  # 없으면 지울 것도 없음
            pass

    existing = {c if isinstance(c, str) else c.name for c in client.list_collections()}
    if name not in existing:
        return client.create_collection(
            name, configuration={"hnsw": {"space": "cosine"}}, metadata=meta, embedding_function=None
        )

    col = client.get_collection(name, embedding_function=None)
    saved = col.metadata or {}
    for key, want in meta.items():
        if saved.get(key) != want:
            raise IndexMismatchError(
                f"컬렉션 '{name}'은 {key}={saved.get(key)!r}로 만들어졌는데 지금 설정은 {want!r}입니다. "
                f"`python -m rag.index --full`로 처음부터 다시 색인하세요."
            )
    return col


def _stored_hashes(col) -> dict[str, str]:
    """Chroma에 저장된 {chunk id: content_hash}. 한 번에 많이 못 가져오므로 나눠서 읽습니다."""
    stored: dict[str, str] = {}
    offset, page = 0, 1000
    while True:
        got = col.get(include=["metadatas"], limit=page, offset=offset)
        for cid, meta in zip(got["ids"], got["metadatas"]):
            stored[cid] = (meta or {}).get("content_hash", "")
        if len(got["ids"]) < page:
            return stored
        offset += page


def _check_vectors(vectors: list[list[float]], expected: int, dim: int) -> None:
    """저장 직전 마지막 검사. 개수나 길이가 이상한 벡터가 Chroma에 들어가면 이후 검색이 전부 틀어집니다.

    (GeminiEmbedder도 같은 검사를 하지만, 어떤 Embedder가 들어와도 여기서 한 번 더 막습니다.)
    """
    if len(vectors) != expected:
        raise EmbeddingError(f"chunk {expected}개를 보냈는데 벡터 {len(vectors)}개가 돌아왔습니다.")
    for v in vectors:
        if len(v) != dim:
            raise EmbeddingError(f"벡터 길이가 {len(v)}입니다. 설정한 차원은 {dim}입니다.")


# ---------- 증분 색인 ----------

@dataclass
class IndexReport:
    added: int = 0                  # 새로 저장한 chunk
    updated: int = 0                # 내용이 바뀌어 덮어쓴 chunk
    skipped: int = 0                # 해시가 같아 건너뛴 chunk (API 호출 없음)
    deleted: int = 0                # Chroma에서 지운 옛 chunk
    failed: list[str] = field(default_factory=list)   # 임베딩에 실패한 chunk id
    errors: list[str] = field(default_factory=list)   # 실패 이유
    total: int = 0                  # 색인 후 컬렉션 전체 chunk 수 (run_index가 채움)

    def summary(self) -> str:
        line = f"추가 {self.added}, 갱신 {self.updated}, 건너뜀 {self.skipped}, 삭제 {self.deleted}, 실패 {len(self.failed)}"
        return line + ("\n" + "\n".join(f"  - {e}" for e in self.errors) if self.errors else "")


def sync_index(
    chunks: list[Chunk],
    embedder: Embedder,
    col,
    batch_size: int = 20,
    min_interval: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
) -> IndexReport:
    """chunk 목록에 맞춰 Chroma를 맞춥니다. 3단계의 핵심 함수입니다."""
    report = IndexReport()
    ids = [c.chunk_id for c in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError("chunk_id가 중복되었습니다. chunk id 규칙(post-N#kind-i)을 확인하세요.")

    # ① 이미 저장된 것과 비교해서 "할 일" 나누기
    stored = _stored_hashes(col)
    todo: list[Chunk] = []
    for c in chunks:
        if c.chunk_id not in stored:
            todo.append(c)
        elif stored[c.chunk_id] != c.content_hash:
            todo.append(c)
        else:
            report.skipped += 1

    # ② 배치로 나눠 임베딩 → 성공한 배치는 바로 저장 (뒤에서 실패해도 앞 배치는 남음)
    for start in range(0, len(todo), batch_size):
        batch = todo[start:start + batch_size]
        if start and min_interval:
            sleep(min_interval)                      # 분당 한도를 넘지 않게 요청 사이를 띄움
        try:
            vectors = embedder.embed_documents([(c.metadata.get("title", ""), c.text) for c in batch])
            _check_vectors(vectors, len(batch), embedder.dim)
        except EmbeddingError as e:
            report.failed += [c.chunk_id for c in batch]
            report.errors.append(f"{batch[0].chunk_id} 외 {len(batch) - 1}개: {e}")
            if not e.retryable:                      # 다시 해도 똑같이 실패할 오류(키, 잘못된 요청)는 중단
                rest = todo[start + batch_size:]
                report.failed += [c.chunk_id for c in rest]
                break
            continue                                 # 한도 초과 등은 다음 배치는 될 수도 있어서 계속
        col.upsert(
            ids=[c.chunk_id for c in batch],
            embeddings=vectors,
            documents=[c.text for c in batch],
            metadatas=[
                {**c.metadata, "content_hash": c.content_hash, "embedding_model": embedder.model_id}
                for c in batch
            ],
        )
        for c in batch:
            if c.chunk_id in stored:
                report.updated += 1
            else:
                report.added += 1

    # ③ 지워진 글, 줄어든 chunk의 옛 데이터 삭제
    stale = sorted(set(stored) - set(ids))
    if stale:
        col.delete(ids=stale)
        report.deleted = len(stale)
    return report


# ---------- 명령줄 ----------

# Google이 종료한 임베딩 모델. .env에 옛 값이 남아 있으면 API가 알 수 없는 오류를 내므로 미리 안내합니다.
SHUTDOWN_MODELS = {"text-embedding-004", "embedding-001"}


def build_embedder(fake: bool) -> Embedder:
    dim = int(os.getenv("EMBEDDING_DIM", DEFAULT_DIM))
    if fake:
        return FakeEmbedder(dim=dim)
    # "models/gemini-embedding-2"처럼 앞에 models/가 붙은 표기도 같은 모델이므로 떼어서 통일 (컬렉션 이름이 갈라지지 않게)
    model = os.getenv("EMBEDDING_MODEL", DEFAULT_MODEL).strip().removeprefix("models/")
    if model in SHUTDOWN_MODELS:
        raise EmbeddingError(
            f"EMBEDDING_MODEL={model}은(는) 종료된 모델입니다. .env에서 EMBEDDING_MODEL=gemini-embedding-2 로 바꿔 주세요."
        )
    return GeminiEmbedder(model=model, dim=dim)


def run_index(fake: bool = False, full: bool = False) -> IndexReport:
    """DB 전체를 chunk로 만들고 Chroma와 맞춥니다. 명령줄(main)과 수집기(collector/run.py)가 같이 씁니다.

    DB 연결(create_app 또는 init_engine)은 호출하는 쪽에서 먼저 해 둬야 합니다.
    모델/차원이 맞지 않으면 EmbeddingError, IndexMismatchError를 그대로 올립니다.
    """
    import chromadb

    embedder = build_embedder(fake)
    client = chromadb.PersistentClient(path=chroma_path())
    col = open_collection(client, embedder, full=full)
    chunks = chunk_documents(load_documents_from_db())
    logger.info("모델 %s (%d차원), 컬렉션 %s, chunk %d개", embedder.model_id, embedder.dim, col.name, len(chunks))
    report = sync_index(chunks, embedder, col, embed_batch_size(), embed_min_interval())
    report.total = col.count()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="게시글을 임베딩해서 Chroma에 색인합니다.")
    parser.add_argument("--full", action="store_true", help="컬렉션을 지우고 처음부터 다시 색인")
    parser.add_argument("--fake", action="store_true", help="API 없이 가짜 임베딩으로 실행 (연습용)")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv()                                # 도커 밖에서 실행할 때 .env를 읽음
    except ImportError:
        pass
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    from app import create_app

    create_app()                                     # DB 연결 + 테이블 생성
    try:
        report = run_index(fake=args.fake, full=args.full)
    except (EmbeddingError, IndexMismatchError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    print(report.summary())
    print(f"컬렉션 총 {report.total}개")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
