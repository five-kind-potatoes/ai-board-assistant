"""Agent 근거 질문용 짧은 노트 근거 안내: RagAnswerer.brief와 POST /api/rag/brief.
기존 RAG 답변(ask)과 같은 검색·기준 점수·출처 정책을 쓰고, 답은 노트 조각만 근거로 한 1~2문장 평문이다.
가짜 검색·가짜 LLM만 쓴다(노트 내용을 외부로 보내지 않는다)."""
import pytest

from board import create_app
from board.rag_answer import BRIEF_NONE, RagAnswerer, RagUnavailable


class FakeSearch:
    def __init__(self, hits):
        self.hits = hits

    def search(self, question, k):
        return sorted(self.hits, key=lambda h: -h["score"])[:k]


class FakeChat:
    def __init__(self, answer="TCP는 SYN, SYN-ACK, ACK를 주고받아 연결을 맺습니다.", fail=False):
        self.answer, self.fail, self.calls = answer, fail, []

    def generate(self, instruction, prompt):
        self.calls.append((instruction, prompt))
        if self.fail:
            raise RuntimeError("가짜 LLM 실패")
        return self.answer


CHUNK = "## 연결 수립\n- **SYN** → **SYN-ACK** → **ACK** 순서로 세 번 주고받는다. " + "부연 설명 " * 40


def hit(post_id, title, score, section="", text=CHUNK):
    return {"post_id": post_id, "title": title, "section": section, "score": score, "text": text}


HITS = [hit("p1", "TCP 연결", 0.82, "연결 수립"), hit("p2", "UDP", 0.70, "비연결"), hit("p3", "요리", 0.50, "찌개")]


def test_brief_is_short_llm_explanation_from_kept_chunks_not_a_cut_excerpt():
    chat = FakeChat()
    result = RagAnswerer(FakeSearch(HITS), chat, min_score=0.64).brief("3-way handshake가 뭐야?")
    assert result["grounded"] is True
    assert result["answer"] == "TCP는 SYN, SYN-ACK, ACK를 주고받아 연결을 맺습니다."
    assert "##" not in result["answer"] and "**" not in result["answer"] and "부연 설명" not in result["answer"]
    assert result["sources"] == [{"id": "p1", "title": "TCP 연결", "section": "연결 수립"},
                                 {"id": "p2", "title": "UDP", "section": "비연결"}]
    [(instruction, prompt)] = chat.calls
    assert "1~2문장" in instruction and BRIEF_NONE in instruction
    assert "질문: 3-way handshake가 뭐야?" in prompt and "찌개" not in prompt  # 기준 점수 미만 조각은 근거에서 뺀다


def test_brief_without_kept_chunks_is_ungrounded_and_calls_no_llm():
    chat = FakeChat()
    result = RagAnswerer(FakeSearch([hit("p3", "요리", 0.5)]), chat, min_score=0.64).brief("q")
    assert result == {"answer": "", "grounded": False, "sources": []} and chat.calls == []


def test_brief_model_saying_context_is_insufficient_gives_no_sources():
    for reply in (BRIEF_NONE, f" {BRIEF_NONE}\n", f"근거가 부족합니다. {BRIEF_NONE}"):
        result = RagAnswerer(FakeSearch(HITS), FakeChat(reply), min_score=0.64).brief("q")
        assert result == {"answer": "", "grounded": False, "sources": []}, reply


@pytest.mark.parametrize("chat", [FakeChat(fail=True), FakeChat(""), FakeChat("  \n ")])
def test_brief_model_error_or_empty_reply_is_unavailable(chat):
    with pytest.raises(RagUnavailable):
        RagAnswerer(FakeSearch(HITS), chat, min_score=0.64).brief("q")


def test_brief_keeps_first_two_sentences_as_plain_text():
    chat = FakeChat("**TCP**는 세 번 주고받습니다.\n\n- `SYN`으로 시작합니다! 그다음 SYN-ACK가 옵니다. 마지막은 ACK입니다.")
    result = RagAnswerer(FakeSearch(HITS), chat, min_score=0.64).brief("q")
    assert result["answer"] == "TCP는 세 번 주고받습니다. SYN으로 시작합니다!"


def test_brief_too_long_single_sentence_is_unavailable_instead_of_cut():
    with pytest.raises(RagUnavailable):
        RagAnswerer(FakeSearch(HITS), FakeChat("가" * 400), min_score=0.64).brief("q")


# --- HTTP ---

class Embed:
    def documents(self, items):
        return [[1.0, 0.0] for _ in items]

    def query(self, text):
        return [1.0, 0.0]


def app_with(tmp_path, chat):
    return create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True, "RAG_EMBED": Embed(), "RAG_CHAT": chat,
                       "RAG_CHROMA_DIR": str(tmp_path / "chroma")})


def test_brief_api_validates_and_reports_empty_index_as_ungrounded(tmp_path):
    app = app_with(tmp_path, FakeChat())
    web = app.test_client()
    assert web.post("/api/rag/brief", json={"question": " "}).status_code == 400
    assert web.post("/api/rag/brief", json={"question": "q", "x": 1}).status_code == 400
    res = web.post("/api/rag/brief", json={"question": "TCP?"})
    assert res.status_code == 200 and res.get_json() == {"answer": "", "grounded": False, "sources": []}


def test_brief_api_maps_model_failure_to_503(tmp_path):
    app = app_with(tmp_path, FakeChat(fail=True))
    app.extensions["rag_answerer"]._index = FakeSearch(HITS)
    res = app.test_client().post("/api/rag/brief", json={"question": "TCP?"})
    assert res.status_code == 503 and "가짜" not in res.get_json()["error"]["message"]


def test_brief_api_without_ai_is_503(tmp_path):
    res = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True}).test_client().post(
        "/api/rag/brief", json={"question": "q"})
    assert res.status_code == 503 and "GEMINI_API_KEY" in res.get_json()["error"]["message"]
