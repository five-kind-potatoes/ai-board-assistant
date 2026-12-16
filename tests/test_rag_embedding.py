"""RAG 3단계 (1/2): 임베딩. 실제 API는 부르지 않고 가짜 클라이언트로 확인합니다."""
import math
from types import SimpleNamespace

import pytest
from google.genai import errors

from rag.embedding import EmbeddingError, FakeEmbedder, GeminiEmbedder, call_with_retry


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))   # 정규화된 벡터라 내적 = 코사인 유사도


# ---------- FakeEmbedder (n-gram 해싱) ----------

def test_fake_is_deterministic_normalized_and_right_size():
    f = FakeEmbedder()
    v1, v2 = f.embed_query("이더리움 ETF 유입"), f.embed_query("이더리움 ETF 유입")
    assert v1 == v2 and len(v1) == 768
    assert math.isclose(sum(x * x for x in v1), 1.0, rel_tol=1e-9)


def test_fake_similar_text_is_closer_than_unrelated_text():
    f = FakeEmbedder()
    q = f.embed_query("이더리움 현물 ETF 자금 유입")
    near = f.embed_query("이더리움 ETF에 자금이 유입됐다")
    far = f.embed_query("도지코인 결제 도입 소식")
    assert cosine(q, near) > cosine(q, far) + 0.2


def test_fake_known_limit_no_meaning_only_letters():
    # 알려진 한계: 의미가 같아도 글자가 안 겹치면 가깝지 않다. (진짜 임베딩과의 차이)
    f = FakeEmbedder()
    assert cosine(f.embed_query("이더리움"), f.embed_query("ETH")) < 0.1


def test_fake_handles_empty_text_and_counts_calls():
    f = FakeEmbedder()
    assert f.embed_query("") == [0.0] * 768
    f.embed_documents([("제목", "본문"), ("제목2", "본문2")])
    assert f.calls == 2 and f.texts_embedded == 3


# ---------- GeminiEmbedder: 요청 모양 ----------

class FakeClient:
    """google-genai 클라이언트 흉내. 응답은 차례대로 꺼내 쓰고, 요청은 기록합니다."""

    def __init__(self, *responses, dim=768):
        self.responses = list(responses)
        self.requests = []
        self.dim = dim
        self.models = SimpleNamespace(embed_content=self._embed)

    def _embed(self, model, contents, config):
        self.requests.append((model, contents, config))
        if self.responses:
            r = self.responses.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1] * self.dim) for _ in contents])


def api_error(code):
    return errors.ClientError(code, {"error": {"message": f"fake {code}"}}) if code < 500 \
        else errors.ServerError(code, {"error": {"message": f"fake {code}"}})


def test_documents_and_queries_use_different_prefixes_and_separate_contents():
    client = FakeClient()
    g = GeminiEmbedder(api_key="k", client=client)
    g.embed_documents([("비트코인 ETF", "본문1"), ("", "본문2")])
    g.embed_query("이더리움 소식?")
    (model, contents, config), (_, qcontents, _) = client.requests
    assert model == "gemini-embedding-2" and config.output_dimensionality == 768
    assert len(contents) == 2                                   # 입력마다 Content 하나 → 벡터도 각각
    assert contents[0].parts[0].text == "title: 비트코인 ETF | text: 본문1"
    assert contents[1].parts[0].text == "title: none | text: 본문2"
    assert qcontents[0].parts[0].text == "task: search result | query: 이더리움 소식?"


def test_empty_input_makes_no_api_call():
    client = FakeClient()
    assert GeminiEmbedder(api_key="k", client=client).embed_documents([]) == []
    assert client.requests == []


def test_missing_api_key_gives_clear_error(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(EmbeddingError, match="GOOGLE_API_KEY"):
        GeminiEmbedder()


# ---------- 재시도 ----------

def test_429_twice_then_success_waits_with_backoff():
    sleeps = []
    client = FakeClient(api_error(429), api_error(503))
    g = GeminiEmbedder(api_key="k", client=client, sleep=sleeps.append)
    assert len(g.embed_documents([("t", "x")])[0]) == 768
    assert len(client.requests) == 3
    assert len(sleeps) == 2 and 1 <= sleeps[0] < 2 and 2 <= sleeps[1] < 3      # 1초+α, 2초+α


def test_400_fails_immediately_without_retry():
    sleeps = []
    client = FakeClient(api_error(400))
    g = GeminiEmbedder(api_key="k", client=client, sleep=sleeps.append)
    with pytest.raises(EmbeddingError) as e:
        g.embed_query("x")
    assert e.value.retryable is False and sleeps == [] and len(client.requests) == 1


def test_gives_up_after_max_retries_and_stays_retryable():
    client = FakeClient(*[api_error(429)] * 10)
    g = GeminiEmbedder(api_key="k", client=client, sleep=lambda s: None, max_retries=3)
    with pytest.raises(EmbeddingError) as e:
        g.embed_query("x")
    assert e.value.retryable is True and len(client.requests) == 4      # 처음 1번 + 재시도 3번


def test_timeout_is_retried():
    client = FakeClient(TimeoutError("timed out"))
    g = GeminiEmbedder(api_key="k", client=client, sleep=lambda s: None)
    assert len(g.embed_query("x")) == 768 and len(client.requests) == 2


def test_backoff_is_capped():
    sleeps, calls = [], {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 8:
            raise EmbeddingError("busy", retryable=True)
        return "ok"

    assert call_with_retry(flaky, max_retries=10, max_delay=5.0, sleep=sleeps.append, jitter=lambda: 0) == "ok"
    assert sleeps == [1, 2, 4, 5, 5, 5, 5]


# ---------- 검증과 보안 ----------

def test_wrong_dimension_from_api_is_rejected():
    g = GeminiEmbedder(api_key="k", client=FakeClient(dim=3072))
    with pytest.raises(EmbeddingError, match="3072"):
        g.embed_query("x")


def test_wrong_count_from_api_is_rejected():
    merged = SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1] * 768)])   # 2개 보냈는데 1개만 옴
    g = GeminiEmbedder(api_key="k", client=FakeClient(merged))
    with pytest.raises(EmbeddingError, match="2개"):
        g.embed_documents([("a", "x"), ("b", "y")])


def test_api_key_never_appears_in_error_messages():
    secret = "AIzaSECRET123"
    client = FakeClient(errors.ClientError(403, {"error": {"message": f"bad key {secret}"}}))
    g = GeminiEmbedder(api_key=secret, client=client)
    with pytest.raises(EmbeddingError) as e:
        g.embed_query("x")
    assert secret not in str(e.value) and "***" in str(e.value)
