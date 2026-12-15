"""관심사 유사 매칭(3차 B 개정, G26b): 직접 일치(태그·제목) → embedding 유사 일치 → 없음.
가짜 embedding·임시 Chroma 폴더·임시 MongoDB DB만 쓴다. 실제 Gemini를 부르지 않는다."""
import json
import math
import os
import uuid

import pytest

from board import create_app
from board import study
from board.rag_index import GeminiEmbedder, open_index

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")
needs_mongo = pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")


class GroupEmbed:
    """정규화 문자열을 무리(group)별 같은 방향 벡터로 바꾼다. 무리 밖 문자열은 서로 직교한다.
    near: {문자열: (무리 이름, cos)} 이면 그 무리 방향과 정확히 cos 만큼 가까운 벡터."""

    DIM = 64

    def __init__(self, groups=(), near=None):
        self.group = {t: g for g, members in enumerate(groups) for t in members}
        self.near = near or {}
        self.solo = {}
        self.calls, self.fail = [], False

    def _axis(self, key):
        return self.group[key] if key in self.group else len(self.group) + self.solo.setdefault(key, len(self.solo) + 20)

    def terms(self, texts):
        self.calls.append(list(texts))
        if self.fail:
            raise RuntimeError("가짜 embedding 실패")
        out = []
        for t in texts:
            v = [0.0] * self.DIM
            if t in self.near:
                base, cos = self.near[t]
                v[self._axis(base) % self.DIM] = cos
                v[(self._axis(t) + 7) % self.DIM] = math.sqrt(1 - cos * cos)
            else:
                v[self._axis(t) % self.DIM] = 1.0
            out.append(v)
        return out

    # 글 저장 시 post_chunks 색인 동기화가 부르는 자리(이 테스트의 관심 밖).
    def documents(self, items):
        return [[1.0, 0.0] for _ in items]

    def query(self, text):
        return [1.0, 0.0]


def rows(*items):
    return [{"id": i, "title": t, "status": st, "updated_after_check": False, "last_checked_at": None, "quiz_available": True, "score": 50}
            for i, t, st in items]


def vectors_for(embed, interests, rs, tags):
    texts = sorted(study.similarity_texts(interests, rs, tags))
    return dict(zip(texts, embed.terms(texts)))


# --- 순수 매칭(DB·Chroma 없음) ---

def test_g26b_similar_match_covers_terms_that_direct_match_misses_and_reports_matched_word():
    interests = [{"name": "Network", "keywords": []}, {"name": "AI", "keywords": ["QUIC"]}, {"name": "보안", "keywords": []}]
    rs = rows(("a", "TCP 정리", "review"), ("b", "트랜스포머 구조", "unchecked"), ("c", "요리", "checked"))
    tags = {"a": ["네트워크"], "b": ["LLM"], "c": []}
    embed = GroupEmbed(groups=[["network", "네트워크"], ["ai", "llm"]])
    result = study.interest_analysis(interests, rs, tags, vectors_for(embed, interests, rs, tags), min_score=0.8)
    net, ai, sec = result["interests"]
    assert [(n["id"], n["match"]) for n in net["notes"]] == [("a", [{"term": "Network", "by": "similar", "matched": "네트워크"}])]
    assert net["uncovered_terms"] == []  # 유사 일치도 '노트 없음'이 아니다
    assert [(n["id"], n["match"]) for n in ai["notes"]] == [("b", [{"term": "AI", "by": "similar", "matched": "LLM"}])]
    assert ai["uncovered_terms"] == ["QUIC"]  # 직접·유사 모두 없을 때만
    assert sec["notes"] == [] and sec["uncovered_terms"] == ["보안"]
    assert result["unmatched_count"] == 1
    flat = json.dumps(result, ensure_ascii=False)
    for word in ("cos", "percent", "%", "sufficient"):
        assert word not in flat  # 유사도 값·비율은 응답에 넣지 않는다
    # 노트별 학습 점수(score)만 있고 유사도 점수는 없다
    assert {k for i in result["interests"] for n in i["notes"] for k in n} <= {"id", "title", "status", "score", "updated_after_check", "match"}
    assert all("score" not in m for i in result["interests"] for n in i["notes"] for m in n["match"])


def test_g26b_direct_match_wins_over_similar_for_the_same_term_and_note():
    interests = [{"name": "네트워크", "keywords": []}]
    rs = rows(("a", "네트워크 계층", "review"))
    tags = {"a": ["Network"]}  # 제목 포함(직접)이면서 태그가 유사
    embed = GroupEmbed(groups=[["network", "네트워크"]])
    [net] = study.interest_analysis(interests, rs, tags, vectors_for(embed, interests, rs, tags), min_score=0.8)["interests"]
    assert net["notes"][0]["match"] == [{"term": "네트워크", "by": "title"}]


def test_g26b_threshold_is_inclusive_and_picks_the_closest_tag_or_title():
    interests = [{"name": "AI", "keywords": []}]
    rs = rows(("a", "딥러닝", "unchecked"), ("b", "머신러닝", "unchecked"))
    tags = {"a": [], "b": []}
    embed = GroupEmbed(near={"딥러닝": ("ai", 0.75), "머신러닝": ("ai", 0.7499)})
    vectors = vectors_for(embed, interests, rs, tags)
    [ai] = study.interest_analysis(interests, rs, tags, vectors, min_score=0.75)["interests"]
    assert [n["id"] for n in ai["notes"]] == ["a"]  # 0.75 == 기준이면 일치, 0.7499는 아님
    # 태그와 제목이 모두 기준을 넘으면 더 가까운 쪽 단어를 보인다
    rs2 = rows(("c", "딥러닝", "unchecked"))
    tags2 = {"c": ["LLM"]}
    embed2 = GroupEmbed(groups=[["ai", "llm"]], near={"딥러닝": ("ai", 0.8)})
    [ai2] = study.interest_analysis(interests, rs2, tags2, vectors_for(embed2, interests, rs2, tags2), min_score=0.75)["interests"]
    assert ai2["notes"][0]["match"] == [{"term": "AI", "by": "similar", "matched": "LLM"}]


def test_g26b_without_vectors_keeps_direct_only_behaviour():
    interests = [{"name": "Network", "keywords": []}]
    rs = rows(("a", "TCP", "review"))
    tags = {"a": ["네트워크"]}
    [net] = study.interest_analysis(interests, rs, tags)["interests"]
    assert net["notes"] == [] and net["uncovered_terms"] == ["Network"]


def test_g26b_similarity_texts_are_normalized_terms_tags_and_titles():
    interests = [{"name": " ＡＩ ", "keywords": ["LLM"]}]
    rs = rows(("a", "TCP  정리", "review"))
    assert study.similarity_texts(interests, rs, {"a": ["Network"]}) == {"ai", "llm", "network", "tcp 정리"}
    assert study.similarity_texts([], rs, {"a": ["x"]}) == set()  # 관심사가 없으면 embedding 할 것이 없다


# --- 용어 벡터 캐시(별도 Chroma 컬렉션) ---

def test_g26b_term_cache_embeds_only_missing_texts_and_never_touches_post_chunks(tmp_path):
    from board.term_vectors import open_term_vectors
    path = str(tmp_path / "chroma")
    embed = GroupEmbed()
    posts = open_index(path, embed)
    posts.collection.add(ids=["p1"], embeddings=[[1.0, 0.0]], documents=["본문"],
                         metadatas=[{"post_id": "p1", "title": "t", "fingerprint": "f", "kind": "body", "section": ""}])
    cache = open_term_vectors(path, embed, "model-a:768")
    first = cache.vectors({"ai", "llm"})
    assert sorted(embed.calls[0]) == ["ai", "llm"] and set(first) == {"ai", "llm"}
    second = cache.vectors({"ai", "network"})
    assert embed.calls[1] == ["network"]  # 캐시에 있는 ai는 다시 embedding 하지 않는다
    assert second["ai"] == first["ai"]
    assert cache.vectors(set()) == {} and len(embed.calls) == 2
    # 모델이 바뀌면 같은 문자열도 다시 만든다(키 = 모델 + 정규화 문자열)
    open_term_vectors(path, embed, "model-b:768").vectors({"ai"})
    assert embed.calls[2] == ["ai"]
    # 다시 열어도(서버 재시작) 캐시가 남는다
    reopened = open_term_vectors(path, embed, "model-a:768")
    reopened.vectors({"ai", "llm", "network"})
    assert len(embed.calls) == 3
    # 노트 색인 컬렉션은 그대로, 캐시에는 원문 문자열을 저장하지 않는다
    assert posts.collection.count() == 1 and posts.collection.get(ids=["p1"])["documents"] == ["본문"]
    stored = cache.collection.get(include=["documents", "metadatas"])
    assert cache.collection.name != posts.collection.name
    assert all(d is None for d in stored["documents"]) and "ai" not in json.dumps(stored["ids"])


def test_g26b_term_cache_failure_raises_and_stores_nothing(tmp_path):
    from board.term_vectors import open_term_vectors
    embed = GroupEmbed()
    embed.fail = True
    cache = open_term_vectors(str(tmp_path / "chroma"), embed, "m:768")
    with pytest.raises(RuntimeError):
        cache.vectors({"ai"})
    assert cache.collection.count() == 0


def test_g26b_gemini_terms_use_calibrated_classification_format_one_content_per_text():
    class Models:
        def __init__(self):
            self.contents = None

        def embed_content(self, model, contents, config):
            self.contents = contents
            return type("R", (), {"embeddings": [type("E", (), {"values": [0.1]})() for _ in contents]})()

    client = type("C", (), {"models": Models()})()
    vectors = GeminiEmbedder("gemini-embedding-2", 768, client=client).terms(["ai", "네트워크"])
    assert vectors == [[0.1], [0.1]]
    assert [c.parts[0].text for c in client.models.contents] == [
        "task: classification | query: ai", "task: classification | query: 네트워크"]


# --- HTTP API ---

@pytest.fixture
def similar_app(tmp_path):
    from tests.test_study import FakeChat
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    chat = FakeChat()
    embed = GroupEmbed(groups=[["network", "네트워크"], ["ai", "llm"]])
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True, "RAG_CHAT": chat,
                      "RAG_EMBED": embed, "RAG_CHROMA_DIR": str(tmp_path / "chroma"), "INTEREST_SIMILAR_MIN": 0.8})
    yield app, app.test_client(), chat, embed
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


def post_with(client, title, tags=(), body="본문 비밀 문장"):
    res = client.post("/api/posts", json={"title": title, "body": body, "tags": list(tags)})
    assert res.status_code == 201
    return res.get_json()


@needs_mongo
def test_g26b_direction_reports_similar_matches_and_new_prompt_criteria(similar_app):
    _, client, chat, embed = similar_app
    tcp = post_with(client, "TCP", ["네트워크"])
    llm = post_with(client, "트랜스포머", ["LLM"])
    post_with(client, "요리")
    client.put("/api/study/interests", json={"interests": [{"name": "Network", "keywords": []},
                                                          {"name": "AI", "keywords": ["QUIC"]}]})
    body = client.get("/api/study/direction").get_json()
    net, ai = body["interests"]
    assert [(n["id"], n["match"]) for n in net["notes"]] == [(tcp["id"], [{"term": "Network", "by": "similar", "matched": "네트워크"}])]
    assert [(n["id"], n["match"]) for n in ai["notes"]] == [(llm["id"], [{"term": "AI", "by": "similar", "matched": "LLM"}])]
    assert net["uncovered_terms"] == [] and ai["uncovered_terms"] == ["QUIC"]
    assert "similar_error" not in body and body["unmatched_count"] == 1
    assert all("비밀" not in t for call in embed.calls for t in call)  # 본문은 embedding 하지 않는다
    [(_, instruction, prompt)] = chat.of("direction")
    assert "유사" in instruction and "직접" in instruction  # '노트 없는 용어' 기준이 두 단계 모두임을 알린다
    assert "QUIC" in prompt and "비밀" not in prompt


@needs_mongo
def test_g26b_direction_embedding_failure_keeps_direct_matches_topics_and_reports_similar_error(similar_app):
    _, client, chat, embed = similar_app
    tcp = post_with(client, "Network 기초")
    post_with(client, "TCP", ["네트워크"])
    client.put("/api/study/interests", json={"interests": [{"name": "Network", "keywords": []}]})
    chat.replies["direction"] = json.dumps({"new_topics": [{"interest": "Network", "topic": "QUIC", "reason": "다음 단계"}]})
    embed.fail = True
    res = client.get("/api/study/direction")
    assert res.status_code == 200
    body = res.get_json()
    [net] = body["interests"]
    assert [(n["id"], n["match"]) for n in net["notes"]] == [(tcp["id"], [{"term": "Network", "by": "title"}])]
    assert body["similar_error"] and body["new_topics"] and "topics_error" not in body
    [(_, _, prompt)] = chat.of("direction")
    assert "직접 일치만" in prompt  # 유사 매칭 없이 만든 '노트 없는 용어'임을 LLM에도 알린다
    embed.fail = False
    assert "similar_error" not in client.get("/api/study/direction").get_json()


@needs_mongo
def test_g26b_direction_without_interests_does_not_embed(similar_app):
    _, client, _, embed = similar_app
    post_with(client, "TCP", ["네트워크"])
    body = client.get("/api/study/direction").get_json()
    assert body == {"goal": None, "interests": [], "unmatched_count": 1, "new_topics": []}
    assert embed.calls == []


def test_g26b_direction_without_embedding_reports_direct_only(tmp_path):
    if not TEST_MONGO_URI:
        pytest.skip("TEST_MONGO_URI 미설정")
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True})
    try:
        client = app.test_client()
        post_with(client, "Network 기초")
        client.put("/api/study/interests", json={"interests": [{"name": "Network", "keywords": []}]})
        body = client.get("/api/study/direction").get_json()
        assert len(body["interests"][0]["notes"]) == 1 and body["similar_error"]
    finally:
        app.extensions["mongo_client"].drop_database(db_name)
        app.extensions["mongo_client"].close()
