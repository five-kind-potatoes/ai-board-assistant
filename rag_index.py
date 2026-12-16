"""
rag_index.py — chunks.json을 임베딩해서 Chroma(벡터 DB)에 저장 (적재)
  python rag_index.py               # 시험: 앞 200개만 (1~2분)
  python rag_index.py --all         # 전체 약 1.2만 개 (DeepInfra API, 수 분)
  python rag_index.py --all --reset # 컬렉션 지우고 처음부터
  python rag_index.py --posts       # 게시판 글만 다시 적재 (온통청년 등 새 글 추가 후)
upsert라서 여러 번 실행해도 같은 id는 덮어씀 → 중복 없음
"""

import argparse
import json
import time
from pathlib import Path

import os

import chromadb
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

CHUNKS_PATH = Path("data/chunks.json")
CHROMA_PATH = "chroma_db"
COLLECTION = "policies"
EMBED_MODEL = "Qwen/Qwen3-Embedding-8B"   # DeepInfra API (4096차원). rag.py와 같은 모델이어야 함
EMBED_BATCH = 64                        # API 한 번에 보낼 청크 수
BATCH = 500
TEST_LIMIT = 200

_embed = OpenAI(base_url="https://api.deepinfra.com/v1/openai",
                api_key=os.getenv("DEEPINFRA_API_KEY"))


def embed(texts):
    """글 목록 → 벡터 목록 (DeepInfra 임베딩 API)"""
    resp = _embed.embeddings.create(model=EMBED_MODEL, input=texts, encoding_format="float")
    return [d.embedding for d in resp.data]


def get_collection(reset=False):
    """Chroma 컬렉션 열기. 디스크에 저장되고, 거리는 코사인(0에 가까울수록 비슷)."""
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    if reset:
        try:
            client.delete_collection(COLLECTION)
        except Exception:
            pass
    return client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

def load_chunks(limit=None):
    """chunks.json → (ids, texts, metadatas). limit가 있으면 앞에서 그만큼만."""
    items = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
    if limit:
        items = items[:limit]
    return ([x["id"] for x in items],
            [x["text"] for x in items],
            [x["metadata"] for x in items])

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="전체 적재")
    parser.add_argument("--reset", action="store_true", help="컬렉션 지우고 다시 적재")
    parser.add_argument("--posts", action="store_true", help="게시판 글만 DB에서 바로 읽어 적재 (chunks.json 안 씀)")
    args = parser.parse_args()

    if args.posts:
        from preprocess import build_post_docs   # 글 → 문서 변환은 preprocess와 같은 함수 사용
        docs = build_post_docs()
        ids, texts, metas = [d["id"] for d in docs], [d["text"] for d in docs], [d["metadata"] for d in docs]
    else:
        ids, texts, metas = load_chunks(None if args.all else TEST_LIMIT)
    print(f"적재 대상: {len(ids)}개 ({'게시판 글' if args.posts else '전체' if args.all else '시험'})")

    collection = get_collection(reset=args.reset)

    start = time.time()
    for i in range(0, len(ids), BATCH):
        j = i + BATCH
        vectors = []
        for k in range(i, min(j, len(ids)), EMBED_BATCH):   # 500개를 64개씩 나눠 API 호출
            vectors += embed(texts[k:min(k + EMBED_BATCH, j)])
        collection.upsert(ids=ids[i:j], documents=texts[i:j],
                          embeddings=vectors, metadatas=metas[i:j])
        done = min(j, len(ids))
        elapsed = time.time() - start
        remain = elapsed / done * (len(ids) - done)
        print(f"  {done}/{len(ids)} ({elapsed/60:.1f}분 경과, 약 {remain/60:.1f}분 남음)")

    print( f"끝. '{COLLECTION}' 저장 개수: {collection.count()}")

if __name__ == "__main__":
    main()
