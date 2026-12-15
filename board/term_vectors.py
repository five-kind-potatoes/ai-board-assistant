"""관심사 유사 매칭용 짧은 문자열(관심사 용어·노트 태그·제목) embedding 캐시.
노트 색인(post_chunks)과 다른 Chroma 컬렉션에 (모델, 정규화 문자열)의 해시 키로 벡터만 저장한다(원문 문자열은 저장하지 않음).
Flask를 모르며 embedder(terms)는 주입받는다."""
import hashlib

import chromadb
from chromadb.config import Settings

COLLECTION = "interest_terms"


def open_term_vectors(path, embed, model):
    """model: 키에 넣는 모델 식별자(이름:차원). 모델·차원이 바뀌면 같은 문자열도 새로 만든다."""
    client = chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))
    collection = client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"}, embedding_function=None)
    return TermVectors(collection, embed, model)


class TermVectors:
    def __init__(self, collection, embed, model):
        self.collection = collection
        self._embed = embed
        self._model = model

    def vectors(self, texts):
        """정규화 문자열 집합 → {문자열: 벡터}. 캐시에 없는 것만 embedding 한다. 실패는 예외로 나가고 아무것도 저장하지 않는다."""
        keys = {t: hashlib.sha256(f"{self._model}\0{t}".encode()).hexdigest() for t in texts}
        if not keys:
            return {}
        got = self.collection.get(ids=list(keys.values()), include=["embeddings"])
        found = {i: [float(x) for x in v] for i, v in zip(got["ids"], got["embeddings"])}
        missing = sorted(t for t, k in keys.items() if k not in found)
        if missing:
            new = self._embed.terms(missing)
            if len(new) != len(missing):
                raise RuntimeError("embedding 벡터 수가 입력 수와 다르다")
            ids = [keys[t] for t in missing]
            self.collection.upsert(ids=ids, embeddings=new, metadatas=[{"model": self._model} for _ in ids])
            found.update(zip(ids, ([float(x) for x in v] for v in new)))
        return {t: found[k] for t, k in keys.items()}
