"""RAG 3단계 (1/2): 텍스트 → 숫자 벡터(임베딩).

이 파일에는 임베딩을 만드는 "방법"이 두 가지 있습니다. 둘 다 같은 모양(Embedder)이라서
index.py와 (4단계) 검색 코드는 어느 쪽이 들어왔는지 신경 쓰지 않습니다.

- GeminiEmbedder: 실제 Gemini API 호출. 의미가 비슷하면 벡터도 가깝습니다.
- FakeEmbedder:   API 없이 글자 조각(n-gram)만으로 만드는 가짜 벡터. 테스트와 연습용.

Embedder가 하는 일은 딱 두 가지입니다.
  embed_documents(): 저장할 chunk들을 벡터로 (문서용 표기)
  embed_query():     검색할 질문 하나를 벡터로 (질문용 표기)
문서와 질문은 같은 모델을 쓰되 "표기"가 다릅니다. 이유는 GeminiEmbedder 주석 참고.
"""
import hashlib
import logging
import math
import os
import random
import time
from typing import Callable

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-embedding-2"
DEFAULT_DIM = 768


class UpstreamError(Exception):
    """Gemini 같은 바깥 서비스 호출이 실패했을 때의 공통 오류. 임베딩과 LLM 오류가 이걸 상속합니다.

    message:   사용자에게 보여도 되는 한국어 문장 (키 값은 가려져 있음)
    retryable: True면 잠시 뒤 다시 시도해 볼 만한 오류 (한도 초과, 서버 일시 장애, 시간 초과).
               False면 다시 해도 똑같이 실패할 오류 (키 오류, 잘못된 요청, 형식 이상).
    code:      HTTP 상태 코드를 알면 (429면 "한도 초과"로 따로 안내할 수 있음)
    """

    def __init__(self, message: str, retryable: bool = False, code: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.code = code


class EmbeddingError(UpstreamError):
    """임베딩 호출 실패."""


class Embedder:
    """임베딩 방법이 갖춰야 할 모양. 아래 두 구현이 이를 따릅니다."""

    model_id: str      # 컬렉션 이름과 메타데이터에 기록되는 모델 이름
    dim: int           # 벡터 길이. 바뀌면 기존 벡터와 섞을 수 없습니다

    def embed_documents(self, items: list[tuple[str, str]]) -> list[list[float]]:
        """items = [(제목, chunk 텍스트), ...] → 같은 순서의 벡터 목록."""
        raise NotImplementedError

    def embed_query(self, text: str) -> list[float]:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# 재시도: 무료 API는 한도에 자주 걸립니다 (429). 바로 포기하지 않고 점점 길게 쉬며 다시 시도합니다.
# ---------------------------------------------------------------------------

def call_with_retry(
    fn: Callable[[], object],
    max_retries: int = 5,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[], float] = random.random,
):
    """fn()을 호출하고, retryable 오류면 1초 → 2초 → 4초 ... 쉬며 최대 max_retries번 다시 시도합니다.

    - sleep, jitter를 바깥에서 바꿔 끼울 수 있게 해서, 테스트가 실제로 기다리지 않고 즉시 끝납니다.
    - jitter(0~1 난수)를 더하는 이유: 여러 요청이 똑같은 순간에 재시도하면 또 같이 한도에 걸립니다.
    - retryable이 아닌 오류는 기다려도 소용없으므로 즉시 다시 던집니다.
    """
    attempt = 0
    while True:
        try:
            return fn()
        except UpstreamError as e:
            if not e.retryable or attempt >= max_retries:
                raise
            delay = min(max_delay, base_delay * (2 ** attempt)) + jitter()
            logger.warning("API retry %d/%d in %.1fs: %s", attempt + 1, max_retries, delay, e)
            sleep(delay)
            attempt += 1


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------

class GeminiEmbedder(Embedder):
    """Gemini 임베딩 API 호출. (모델 gemini-embedding-2, 768차원)

    문서와 질문의 "표기"가 다른 이유:
      질문은 짧고 ("이더리움 ETF 소식?"), 문서는 길고 형식이 있습니다. 같은 방식으로 임베딩하면
      둘이 모양이 달라서 가까워지기 어렵습니다. 그래서 모델에게 역할을 글머리로 알려 줍니다.
        문서: "title: {제목} | text: {본문}"
        질문: "task: search result | query: {질문}"
      (Gemini 임베딩 문서가 gemini-embedding-2에 권장하는 표기입니다.)
      이 표기를 문서에는 쓰고 질문에는 안 쓰는 식으로 어긋나면 검색 품질이 조용히 나빠집니다.
      그래서 두 표기를 이 파일 한 곳에만 둡니다.
    """

    # 한 번에 여러 개를 보낼 때, 입력마다 Content로 따로 감싸야 입력마다 벡터가 나옵니다.
    # 그냥 문자열 리스트를 보내면 하나로 합쳐진 벡터 1개가 나옵니다 (공식 문서 설명).
    RETRYABLE_HTTP = {429, 500, 502, 503, 504}

    def __init__(self, api_key: str | None = None, model: str = DEFAULT_MODEL, dim: int = DEFAULT_DIM,
                 client=None, max_retries: int = 5, sleep: Callable[[float], None] = time.sleep):
        self.model_id = model
        self.dim = dim
        self.max_retries = max_retries
        self._sleep = sleep
        # .strip(): .env에 "GOOGLE_API_KEY= 키"처럼 공백이 섞이면 인증이 실패하므로 앞뒤 공백/줄바꿈을 뗍니다
        self._api_key = (api_key or os.getenv("GOOGLE_API_KEY") or "").strip()
        if client is None:
            if not self._api_key:
                raise EmbeddingError(
                    "GOOGLE_API_KEY가 설정되지 않았습니다. .env 파일에 키를 넣어 주세요. "
                    "(키 없이 구조만 시험하려면 `python -m rag.index --fake`)"
                )
            from google import genai  # 키가 없는 환경(테스트)에서 import 비용과 오류를 피하려고 안에서 import

            client = genai.Client(api_key=self._api_key)
        self._client = client

    # --- 표기 (문서용/질문용) ---
    @staticmethod
    def format_document(title: str, text: str) -> str:
        return f"title: {title or 'none'} | text: {text}"

    @staticmethod
    def format_query(text: str) -> str:
        return f"task: search result | query: {text}"

    # --- 공개 메서드 ---
    def embed_documents(self, items: list[tuple[str, str]]) -> list[list[float]]:
        return self._embed([self.format_document(t, x) for t, x in items])

    def embed_query(self, text: str) -> list[float]:
        return self._embed([self.format_query(text)])[0]

    # --- 내부 ---
    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = call_with_retry(lambda: self._call_api(texts), max_retries=self.max_retries, sleep=self._sleep)
        # 방어: 개수나 길이가 다르면 저장 전에 멈춥니다 (Chroma에 잘못된 벡터가 들어가는 것을 막음)
        if len(vectors) != len(texts):
            raise EmbeddingError(f"요청 {len(texts)}개에 결과 {len(vectors)}개가 왔습니다.")
        for v in vectors:
            if len(v) != self.dim:
                raise EmbeddingError(f"벡터 길이가 {len(v)}입니다. 설정한 차원은 {self.dim}입니다.")
        return vectors

    def _call_api(self, texts: list[str]) -> list[list[float]]:
        """API를 한 번 호출합니다. SDK 오류를 우리 EmbeddingError(retryable 구분)로 바꿉니다."""
        from google.genai import errors, types

        contents = [types.Content(parts=[types.Part(text=t)]) for t in texts]
        try:
            res = self._client.models.embed_content(
                model=self.model_id,
                contents=contents,
                config=types.EmbedContentConfig(output_dimensionality=self.dim),
            )
        except errors.APIError as e:
            code = getattr(e, "code", None)
            retryable = code in self.RETRYABLE_HTTP
            raise EmbeddingError(self._redact(f"Gemini API 오류 {code}: {e}"), retryable=retryable, code=code) from None
        except (TimeoutError, ConnectionError) as e:
            raise EmbeddingError(self._redact(f"네트워크 오류: {e}"), retryable=True) from None
        except Exception as e:  # httpx 시간 초과 등 SDK 아래 계층 오류
            name = type(e).__name__
            transient = any(k in name for k in ("Timeout", "Connect", "Network", "Transport"))
            raise EmbeddingError(self._redact(f"{name}: {e}"), retryable=transient) from None
        return [list(e.values) for e in res.embeddings]

    def _redact(self, message: str) -> str:
        """오류 문구에 API 키가 섞여 있으면 가립니다 (로그와 화면에 키가 나가지 않게)."""
        return message.replace(self._api_key, "***") if self._api_key else message


# ---------------------------------------------------------------------------
# 가짜 임베딩 (테스트와 연습용)
# ---------------------------------------------------------------------------

class FakeEmbedder(Embedder):
    """글자 조각(n-gram)을 해싱해서 만드는 가짜 임베딩. API도 키도 필요 없습니다.

    만드는 법 (n=2, 768칸 벡터):
      1) 공백을 뺀 소문자 글자를 2글자씩 겹쳐 자름   "이더리움" → "이더", "더리", "리움"
      2) 각 조각을 해시해서 0~767 중 한 칸을 정함       hash("이더") % 768 = 413
      3) 그 칸의 값을 +1                                 vec[413] += 1
      4) 벡터 길이를 1로 맞춤 (정규화)
    같은 글자 조각이 많은 두 글은 같은 칸이 올라가서 가까운 벡터가 됩니다.

    한계: 글자가 겹쳐야만 가깝습니다. "이더리움"과 "ETH"는 의미가 같아도 안 가깝습니다.
    그래서 이 클래스는 "검색 로직(top-k, 필터, 임계값)이 맞게 도는지" 확인하는 용도입니다.
    의미 검색 품질은 진짜 GeminiEmbedder로 따로 확인해야 합니다.
    """

    def __init__(self, dim: int = DEFAULT_DIM, n: int = 2, model_id: str = "fake-ngram-hash"):
        self.dim = dim
        self.n = n
        self.model_id = model_id
        self.calls = 0              # embed_* 호출 횟수. 테스트가 "API를 안 불렀는지" 확인할 때 씁니다
        self.texts_embedded = 0     # 지금까지 벡터로 만든 텍스트 개수

    def _vector(self, text: str) -> list[float]:
        s = "".join(text.lower().split())
        grams = [s[i:i + self.n] for i in range(max(len(s) - self.n + 1, 1))] if s else []
        vec = [0.0] * self.dim
        for g in grams:
            # hashlib: 실행할 때마다 값이 바뀌는 파이썬 내장 hash() 대신, 항상 같은 값이 나오는 해시
            h = int.from_bytes(hashlib.md5(g.encode("utf-8")).digest()[:8], "big")
            vec[h % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in vec))
        return [x / norm for x in vec] if norm else vec

    def embed_documents(self, items: list[tuple[str, str]]) -> list[list[float]]:
        self.calls += 1
        self.texts_embedded += len(items)
        return [self._vector(f"{title} {text}") for title, text in items]

    def embed_query(self, text: str) -> list[float]:
        self.calls += 1
        self.texts_embedded += 1
        return self._vector(text)
