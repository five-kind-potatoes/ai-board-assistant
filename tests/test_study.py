"""학습 가이드 1차(docs/ARCHITECTURE.md 7절 G01~G12). 가짜 검색·가짜 LLM·임시 MongoDB DB만 쓴다."""
import hashlib
import json
import os
import uuid

import pytest

from board import create_app
from board.study import study_status


def note(post_id, created_at="2026-12-01T00:00:00.000Z", updated_at=None, title=None):
    return {"id": post_id, "title": title or f"노트 {post_id}", "body": "내용", "created_at": created_at, "updated_at": updated_at}


def check(post_id, verdict, created_at, goal="interview"):
    return {"post_id": post_id, "goal": goal, "verdict": verdict, "created_at": created_at}


def by_id(rows):
    return {r["id"]: r for r in rows}


# --- 상태 계산(순수 함수, DB·LLM 없음) ---

def test_g01_note_without_check_is_unchecked_even_with_or_without_goal():
    for goal in ("interview", None):
        [row] = study_status([note("p1")], [], goal)
        assert row == {"id": "p1", "title": "노트 p1", "status": "unchecked", "last_checked_at": None,
                       "updated_after_check": False, "quiz_available": True, "score": 50}
    # 목적이 없으면 기록이 있어도 미확인
    [row] = study_status([note("p1")], [check("p1", "understood", "2026-12-02T00:00:00.000Z")], None)
    assert row["status"] == "unchecked" and row["last_checked_at"] is None


def test_g02_latest_check_wins():
    checks = [check("p1", "understood", "2026-12-02T00:00:00.000Z"), check("p1", "not_yet", "2026-12-03T00:00:00.000Z"),
              check("p2", "partial", "2026-12-02T00:00:00.000Z"), check("p2", "understood", "2026-12-04T00:00:00.000Z")]
    rows = by_id(study_status([note("p1"), note("p2")], list(reversed(checks)), "interview"))
    assert rows["p1"]["status"] == "review" and rows["p1"]["last_checked_at"] == "2026-12-03T00:00:00.000Z"
    assert rows["p2"]["status"] == "checked" and rows["p2"]["last_checked_at"] == "2026-12-04T00:00:00.000Z"
    [row] = study_status([note("p3")], [check("p3", "partial", "2026-12-02T00:00:00.000Z")], "interview")
    assert row["status"] == "review"


def test_g03_checks_of_other_goal_are_ignored():
    checks = [check("p1", "understood", "2026-12-02T00:00:00.000Z", goal="exam"),
              check("p1", "not_yet", "2026-12-01T00:00:00.000Z", goal="interview")]
    assert study_status([note("p1")], checks, "interview")[0]["status"] == "review"
    assert study_status([note("p1")], checks, "exam")[0]["status"] == "checked"
    assert study_status([note("p1")], checks, "expand")[0]["status"] == "unchecked"


def test_g04_note_edited_after_check_keeps_status_and_is_flagged():
    checks = [check("p1", "understood", "2026-12-02T00:00:00.000Z"), check("p2", "understood", "2026-12-02T00:00:00.000Z")]
    rows = by_id(study_status([note("p1", updated_at="2026-12-03T00:00:00.000Z"),
                               note("p2", updated_at="2026-12-01T00:00:00.000Z"), note("p3", updated_at="2026-12-03T00:00:00.000Z")],
                              checks, "interview"))
    assert rows["p1"]["status"] == "checked" and rows["p1"]["updated_after_check"] is True
    assert rows["p2"]["updated_after_check"] is False
    assert rows["p3"]["updated_after_check"] is False  # 확인 기록이 없으면 표시하지 않는다


def test_g05_review_order_then_unchecked_then_checked_newest_note_first_then_id():
    notes = [note("a", "2026-12-01T00:00:00.000Z"), note("b", "2026-12-05T00:00:00.000Z"),
             note("c", "2026-12-03T00:00:00.000Z"), note("e", "2026-12-04T00:00:00.000Z"),
             note("d", "2026-12-04T00:00:00.000Z"), note("f", "2026-12-02T00:00:00.000Z")]
    checks = [check("a", "not_yet", "2026-12-06T00:00:00.000Z"), check("f", "partial", "2026-12-06T00:00:00.000Z"),
              check("b", "understood", "2026-12-06T00:00:00.000Z")]
    rows = study_status(notes, checks, "interview")
    assert [r["id"] for r in rows] == ["f", "a", "d", "e", "c", "b"]
    assert [r["status"] for r in rows] == ["review", "review", "unchecked", "unchecked", "unchecked", "checked"]


def test_checks_of_deleted_notes_do_not_appear():
    rows = study_status([note("p1")], [check("gone", "understood", "2026-12-02T00:00:00.000Z")], "interview")
    assert [r["id"] for r in rows] == ["p1"]


# --- HTTP API (임시 MongoDB DB, 가짜 embedding·검색·LLM) ---

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")
needs_mongo = pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")


class FakeChat:
    """지시문(instruction)의 표지로 호출 종류를 나눠 정해 둔 응답을 돌려준다. 값이 Exception이면 던진다."""

    def __init__(self, **replies):
        self.replies = {"rag": "노트 근거 답변", "suggest": "AI 제안 주제", "quiz": self._distinct_quiz,
                        "judge": json.dumps({"verdict": "partial", "feedback": "ACK 단계가 빠졌다."}), "general": "일반 설명",
                        "direction": json.dumps({"new_topics": [{"interest": "네트워크", "topic": "흐름 제어",
                                                                 "reason": "TCP 다음 단계"}]}, ensure_ascii=False),
                        "topics": json.dumps({"items": [{"topic": "흐름 제어", "reason": "TCP 다음 단계"}]}, ensure_ascii=False),
                        **replies}
        self.calls = []
        self._quizzes = 0

    def _distinct_quiz(self):
        # 실제 LLM처럼 호출마다 다른 질문(노트 단위 중복 질문 금지). 첫 질문은 기존 테스트가 쓰는 문장 그대로.
        self._quizzes += 1
        return "TCP 연결 수립 순서를 설명하라." + ("" if self._quizzes == 1 else f" ({self._quizzes})")

    def kind(self, instruction):
        for kind, marker in (("suggest", "[학습 가이드:제안]"), ("direction", "[학습 가이드:방향]"), ("topics", "[학습 가이드:관련 주제]"), ("quiz", "[학습 가이드:퀴즈]"),
                             ("judge", "[학습 가이드:판단]"), ("general", "학습 보조자")):
            if marker in instruction:
                return kind
        return "rag"

    def generate(self, instruction, prompt):
        kind = self.kind(instruction)
        self.calls.append((kind, instruction, prompt))
        reply = self.replies[kind]
        if isinstance(reply, list):  # 차례대로 응답(마지막 것은 계속)
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if callable(reply):
            reply = reply()
        if isinstance(reply, Exception):
            raise reply
        return reply

    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]


class FakeSearch:
    def __init__(self):
        self.hits, self.fail = [], False

    def search(self, question, k):
        if self.fail:
            raise RuntimeError("가짜 검색 실패")
        return sorted(self.hits, key=lambda h: -h["score"])[:k]


@pytest.fixture
def guide(tmp_path):
    """create_app으로 띄우고 RAG 검색만 가짜로 바꾼다(색인·embedding 없이 정해 둔 조각을 돌려준다)."""
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    chat = FakeChat()
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True, "RAG_CHAT": chat,
                      "RAG_EMBED": _NoEmbed(), "RAG_CHROMA_DIR": str(tmp_path / "chroma")})
    search = FakeSearch()
    app.extensions["rag_answerer"]._index = search
    yield app, app.test_client(), chat, search
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


class _NoEmbed:
    """글 저장 시 색인 동기화가 부르는 embedding. 질문 검색은 FakeSearch가 맡는다."""

    def documents(self, items):
        return [[1.0, 0.0] for _ in items]

    def query(self, text):
        return [1.0, 0.0]

    def terms(self, texts):
        # 관심사 유사 매칭용: 문자열마다 부호가 섞인 해시 벡터라 서로 다른 문자열은 유사 기준(0.87)에 닿지 않는다.
        return [[b / 127.5 - 1 for b in hashlib.sha256(t.encode()).digest()] for t in texts]


def make_post(client, title="TCP", body="# 연결\n\nSYN → SYN-ACK → ACK"):
    res = client.post("/api/posts", json={"title": title, "body": body, "tags": []})
    assert res.status_code == 201
    return res.get_json()


@needs_mongo
def test_g06_goal_defaults_to_null_saves_allowed_values_and_rejects_others(guide):
    app, client, _, _ = guide
    assert client.get("/api/study/profile").get_json() == {"goal": None, "interests": []}
    for goal in ("interview", "exam", "expand"):
        res = client.put("/api/study/profile", json={"goal": goal})
        assert res.status_code == 200 and res.get_json() == {"goal": goal}
        assert client.get("/api/study/profile").get_json() == {"goal": goal, "interests": []}
    for payload in ({"goal": "career"}, {"goal": None}, {"goal": 1}, {}, {"goal": "exam", "x": 1}, [], "exam"):
        res = client.put("/api/study/profile", json=payload)
        assert res.status_code == 400, payload
        assert "error" in res.get_json()
        assert client.get("/api/study/profile").get_json() == {"goal": "expand", "interests": []}


@needs_mongo
def test_status_api_uses_current_goal_review_order_and_excludes_deleted_notes(guide):
    app, client, _, _ = guide
    older, newer, gone = make_post(client, "오래된 노트"), make_post(client, "새 노트"), make_post(client, "지울 노트")
    store = app.extensions["study_store"]
    assert client.get("/api/study/status").get_json() == {"goal": None, "notes": [
        {"id": p["id"], "title": p["title"], "status": "unchecked", "last_checked_at": None,
         "updated_after_check": False, "quiz_available": True, "score": 50}
        for p in (gone, newer, older)]}
    client.put("/api/study/profile", json={"goal": "exam"})
    for p, verdict in ((older, "not_yet"), (gone, "understood"), (newer, "understood")):
        store.add_check({"post_id": p["id"], "goal": "exam", "question": "q", "answer": "a", "verdict": verdict,
                         "feedback": "f"})
    store.add_check({"post_id": older["id"], "goal": "interview", "question": "q", "answer": "a",
                     "verdict": "understood", "feedback": "f"})
    assert client.delete(f"/api/posts/{gone['id']}").status_code == 204
    assert client.put(f"/api/posts/{newer['id']}", json={"title": "새 노트", "body": "고친 본문", "tags": []}).status_code == 200
    body = client.get("/api/study/status").get_json()
    assert body["goal"] == "exam"
    assert [(n["title"], n["status"], n["updated_after_check"]) for n in body["notes"]] == [
        ("오래된 노트", "review", False), ("새 노트", "checked", True)]
    assert all(n["last_checked_at"].endswith("Z") for n in body["notes"])


def hit(post, score, text):
    return {"post_id": post["id"], "title": post["title"], "section": "", "score": score, "text": text}


@needs_mongo
def test_g07_guide_answer_uses_only_kept_chunks_and_sources_carry_status(guide):
    app, client, chat, search = guide
    tcp, cooking = make_post(client, "TCP"), make_post(client, "요리", "김치찌개 레시피 본문")
    client.put("/api/study/profile", json={"goal": "interview"})
    app.extensions["study_store"].add_check({"post_id": tcp["id"], "goal": "interview", "question": "q", "answer": "a",
                                             "verdict": "not_yet", "feedback": "f"})
    search.hits = [hit(tcp, 0.9, "TCP 조각: SYN → SYN-ACK → ACK"), hit(cooking, 0.5, "김치찌개 조각")]
    res = client.post("/api/study/ask", json={"question": "  TCP는 어디까지 봤지?  "})
    assert res.status_code == 200
    body = res.get_json()
    assert body["grounded"] is True and body["answer"] == "노트 근거 답변"
    assert body["answer_html"] == "<p>노트 근거 답변</p>\n"
    assert body["sources"] == [{"id": tcp["id"], "title": "TCP", "status": "review"}]
    assert body["goal_suggestion"] == "AI 제안 주제" and body["goal_suggestion_html"] == "<p>AI 제안 주제</p>\n"
    assert "general_answer" not in body and "suggestion_error" not in body  # 가이드 탭은 일반 설명을 두지 않는다
    [(_, _, rag_prompt)] = chat.of("rag")
    assert "SYN → SYN-ACK → ACK" in rag_prompt and "김치찌개" not in rag_prompt
    assert "TCP는 어디까지 봤지?" in rag_prompt


@needs_mongo
def test_g08_ungrounded_guide_question_skips_grounded_llm_and_has_no_sources(guide):
    _, client, chat, search = guide
    cooking = make_post(client, "요리", "김치찌개 레시피 본문")
    search.hits = [hit(cooking, 0.3, "김치찌개 조각")]
    body = client.post("/api/study/ask", json={"question": "B+ 트리 공부 범위?"}).get_json()
    assert body["grounded"] is False and body["sources"] == [] and "근거" in body["answer"]
    assert chat.of("rag") == []
    assert "general_answer" not in body


@needs_mongo
def test_g09_suggestion_gets_no_note_text_is_labeled_ai_and_its_failure_keeps_grounded_answer(guide):
    app, client, chat, search = guide
    tcp = make_post(client, "TCP", "본문 비밀 문장 SYN-ACK")
    client.put("/api/study/profile", json={"goal": "exam"})
    search.hits = [hit(tcp, 0.9, "조각 본문 비밀 문장 SYN-ACK")]
    client.post("/api/study/ask", json={"question": "시험 범위는?"})
    [(_, instruction, prompt)] = chat.of("suggest")
    assert "시험 범위는?" in prompt and "시험" in prompt and "TCP" in prompt
    assert "비밀 문장" not in prompt and "비밀 문장" not in instruction
    assert "노트" in instruction and "일반 개념 설명" in instruction  # 노트 내용처럼 말하지 않고 일반 설명도 하지 않는다

    for broken in (RuntimeError("제안 실패"), "   "):
        chat.replies["suggest"] = broken
        res = client.post("/api/study/ask", json={"question": "시험 범위는?"})
        assert res.status_code == 200
        body = res.get_json()
        assert body["grounded"] is True and body["answer"] == "노트 근거 답변" and body["sources"][0]["id"] == tcp["id"]
        assert body["suggestion_error"] and "goal_suggestion" not in body


@needs_mongo
def test_guide_ask_rejects_bad_input_and_reports_search_or_grounded_llm_failure_as_503(guide):
    _, client, chat, search = guide
    for payload in ({}, {"question": ""}, {"question": "x" * 1001}, {"question": "q", "extra": 1}):
        assert client.post("/api/study/ask", json=payload).status_code == 400
    search.fail = True
    assert client.post("/api/study/ask", json={"question": "q"}).status_code == 503
    search.fail = False
    tcp = make_post(client, "TCP")
    search.hits = [hit(tcp, 0.9, "조각")]
    chat.replies["rag"] = RuntimeError("LLM 실패")
    res = client.post("/api/study/ask", json={"question": "q"})
    assert res.status_code == 503 and "error" in res.get_json()


MISSING_ID = "0" * 24


@needs_mongo
def test_g10_quiz_needs_goal_and_existing_note_and_uses_note_title_and_body_without_notes(guide):
    _, client, chat, _ = guide
    tcp = make_post(client, "TCP", "본문: SYN → SYN-ACK → ACK")
    client.post(f"/api/posts/{tcp['id']}/comments", json={"body": "댓글 비밀 의견"})
    assert client.post("/api/study/quiz", json={"post_id": tcp["id"]}).status_code == 400  # 목적 미설정
    assert chat.of("quiz") == []
    client.put("/api/study/profile", json={"goal": "interview"})
    for payload in ({}, {"post_id": 1}, {"post_id": tcp["id"], "x": 1}):
        assert client.post("/api/study/quiz", json=payload).status_code == 400, payload
    for missing in (MISSING_ID, "not-an-id"):
        assert client.post("/api/study/quiz", json={"post_id": missing}).status_code == 404
    res = client.post("/api/study/quiz", json={"post_id": tcp["id"]})
    assert res.status_code == 200
    body = res.get_json()
    assert body["post"] == {"id": tcp["id"], "title": "TCP"}
    assert body["question"] == "TCP 연결 수립 순서를 설명하라."
    assert isinstance(body["quiz_token"], str) and body["quiz_token"]
    [(_, instruction, prompt)] = chat.of("quiz")
    assert "기술 면접" in instruction or "기술 면접" in prompt
    assert "TCP" in prompt and "SYN → SYN-ACK → ACK" in prompt and "댓글 비밀 의견" not in prompt

    for broken in (RuntimeError("LLM 실패"), "  "):
        chat.replies["quiz"] = broken
        res = client.post("/api/study/quiz", json={"post_id": tcp["id"]})
        assert res.status_code == 503 and "error" in res.get_json()


def checks_in_db(app):
    return list(app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["study_checks"].find({}, {"_id": 0}))


def get_quiz(client, post):
    res = client.post("/api/study/quiz", json={"post_id": post["id"]})
    assert res.status_code == 200
    return res.get_json()


def answer_payload(quiz, answer="SYN 다음 SYN-ACK", **overrides):
    return {"post_id": quiz["post"]["id"], "question": quiz["question"], "answer": answer,
            "quiz_token": quiz["quiz_token"],
            **({"section_index": quiz["section"]["index"]} if "section" in quiz else
               {"section_index": quiz["questions"][0]["section"]["index"]} if "questions" in quiz else {}),
            **overrides}


@needs_mongo
def test_g11_judged_answer_adds_one_record_and_updates_status(guide):
    app, client, chat, _ = guide
    tcp = make_post(client, "TCP", "본문: SYN → SYN-ACK → ACK")
    client.put("/api/study/profile", json={"goal": "interview"})
    quiz = get_quiz(client, tcp)
    res = client.post("/api/study/checks", json=answer_payload(quiz))
    assert res.status_code == 201
    body = res.get_json()
    assert body["post"] == {"id": tcp["id"], "title": "TCP"} and body["verdict"] == "partial"
    assert body["feedback"] == "ACK 단계가 빠졌다." and body["feedback_html"] == "<p>ACK 단계가 빠졌다.</p>\n"
    [record] = checks_in_db(app)
    from board.study import note_version
    assert {k: v for k, v in record.items() if k != "created_at"} == {
        "post_id": tcp["id"], "goal": "interview", "question": quiz["question"], "answer": "SYN 다음 SYN-ACK",
        "verdict": "partial", "feedback": "ACK 단계가 빠졌다.",
        "note_version": note_version("TCP", "본문: SYN → SYN-ACK → ACK"),
        "section_index": 0, "section_total": 1, "section_title": "본문"}
    assert body["created_at"].endswith("Z")
    [(_, instruction, prompt)] = chat.of("judge")
    assert "노트" in instruction and "JSON" in instruction
    assert "SYN → SYN-ACK → ACK" in prompt and quiz["question"] in prompt and "SYN 다음 SYN-ACK" in prompt
    [row] = client.get("/api/study/status").get_json()["notes"]
    assert row["status"] == "review" and row["last_checked_at"] == body["created_at"]

    chat.replies["judge"] = "```json\n" + json.dumps({"verdict": "understood", "feedback": "좋다"}) + "\n```"
    assert client.post("/api/study/checks", json=answer_payload(quiz)).get_json()["verdict"] == "understood"
    assert client.get("/api/study/status").get_json()["notes"][0]["status"] == "checked"
    assert len(checks_in_db(app)) == 1  # 같은 질문을 다시 내면 저장된 기록을 고친다(점수 개편)


@needs_mongo
def test_g11_client_verdict_bad_input_and_quiz_binding_mismatch_are_rejected_without_record(guide):
    app, client, _, _ = guide
    tcp, other = make_post(client, "TCP"), make_post(client, "소켓")
    assert client.post("/api/study/checks", json={"post_id": tcp["id"], "question": "q", "answer": "a",
                                                  "quiz_token": "x"}).status_code == 400  # 목적 미설정
    client.put("/api/study/profile", json={"goal": "interview"})
    quiz, other_quiz = get_quiz(client, tcp), get_quiz(client, other)
    bad = [answer_payload(quiz, verdict="understood"), answer_payload(quiz, answer="   "),
           answer_payload(quiz, answer="x" * 5001), {k: v for k, v in answer_payload(quiz).items() if k != "quiz_token"},
           answer_payload(quiz, post_id=other["id"]), answer_payload(quiz, question="다른 질문"),
           answer_payload(quiz, quiz_token=other_quiz["quiz_token"]), answer_payload(quiz, quiz_token="위조"),
           answer_payload(quiz, quiz_token=quiz["quiz_token"][:-2] + "AA")]
    for payload in bad:
        res = client.post("/api/study/checks", json=payload)
        assert res.status_code == 400, payload
        assert "error" in res.get_json()
    client.put("/api/study/profile", json={"goal": "exam"})  # 퀴즈를 받은 뒤 목적이 바뀌었다
    assert client.post("/api/study/checks", json=answer_payload(quiz)).status_code == 400
    client.put("/api/study/profile", json={"goal": "interview"})
    assert client.delete(f"/api/posts/{tcp['id']}").status_code == 204
    assert client.post("/api/study/checks", json=answer_payload(quiz)).status_code == 404
    assert checks_in_db(app) == []


@needs_mongo
@pytest.mark.parametrize("reply", [RuntimeError("LLM 실패"), "판단 아님", json.dumps({"verdict": "correct", "feedback": "f"}),
                                   json.dumps({"verdict": "understood", "feedback": "  "}),
                                   json.dumps({"verdict": "understood", "feedback": "f", "score": 1}),
                                   json.dumps(["understood"])])
def test_g11_llm_failure_or_bad_judgement_is_503_without_record_or_logged_content(guide, caplog, reply):
    app, client, chat, _ = guide
    tcp = make_post(client, "TCP", "로그에 남으면 안 되는 본문")
    client.put("/api/study/profile", json={"goal": "interview"})
    quiz = get_quiz(client, tcp)
    chat.replies["judge"] = reply
    res = client.post("/api/study/checks", json=answer_payload(quiz, answer="로그에 남으면 안 되는 답"))
    assert res.status_code == 503 and "error" in res.get_json()
    assert checks_in_db(app) == []
    assert "로그에 남으면 안 되는" not in caplog.text


@needs_mongo
def test_g12_check_records_stay_out_of_notes_and_rag_index(guide):
    app, client, _, _ = guide
    tcp = make_post(client, "TCP")
    client.put("/api/study/profile", json={"goal": "interview"})
    quiz = get_quiz(client, tcp)
    index = app.extensions["rag_sync"].index
    before = index.collection.get(include=["documents"])
    assert client.post("/api/study/checks", json=answer_payload(quiz, answer="색인에 들어가면 안 되는 답")).status_code == 201
    after = index.collection.get(include=["documents"])
    assert (sorted(after["ids"]), sorted(after["documents"])) == (sorted(before["ids"]), sorted(before["documents"]))
    assert all("색인에 들어가면 안 되는 답" not in d and "ACK 단계가 빠졌다" not in d for d in after["documents"])
    post = client.get(f"/api/posts/{tcp['id']}").get_json()
    assert post["comment_count"] == 0 and post["comments"] == []

@needs_mongo
def test_g14_note_revision_bound_to_quiz_before_and_during_judgement(guide):
    app, client, chat, _ = guide
    post = make_post(client)
    client.put("/api/study/profile", json={"goal": "interview"})
    old = get_quiz(client, post)
    assert client.put(f"/api/posts/{post['id']}", json={"title": "TCP", "body": "수정된 본문", "tags": []}).status_code == 200
    assert client.post("/api/study/checks", json=answer_payload(old)).status_code == 409
    assert chat.of("judge") == [] and checks_in_db(app) == []

    current = get_quiz(client, post)
    generate = chat.generate
    def change_during_judgement(instruction, prompt):
        if "[학습 가이드:판단]" in instruction:
            assert client.put(f"/api/posts/{post['id']}", json={"title": "TCP", "body": "판단 중 바뀐 본문", "tags": []}).status_code == 200
        return generate(instruction, prompt)
    chat.generate = change_during_judgement
    assert client.post("/api/study/checks", json=answer_payload(current)).status_code == 409
    assert checks_in_db(app) == []
    chat.generate = generate

    latest = get_quiz(client, post)
    assert client.post("/api/study/checks", json=answer_payload(latest)).status_code == 201
    [record] = checks_in_db(app)
    assert isinstance(record["note_version"], str) and record["note_version"]
    assert client.put(f"/api/posts/{post['id']}", json={"title": "TCP", "body": "판단 뒤 바뀐 본문", "tags": []}).status_code == 200
    [row] = client.get("/api/study/status").get_json()["notes"]
    assert row["updated_after_check"] is True

@needs_mongo
def test_g15_goal_switch_during_judgement_rejects_without_cross_goal_record(guide):
    app, client, chat, _ = guide
    post = make_post(client)
    client.put("/api/study/profile", json={"goal": "interview"})
    quiz = get_quiz(client, post)
    generate = chat.generate
    def switch_goal(instruction, prompt):
        if "[학습 가이드:판단]" in instruction:
            assert client.put("/api/study/profile", json={"goal": "exam"}).status_code == 200
        return generate(instruction, prompt)
    chat.generate = switch_goal
    assert client.post("/api/study/checks", json=answer_payload(quiz)).status_code == 409
    assert checks_in_db(app) == []

@needs_mongo
def test_g16_long_note_is_segmented_without_silent_truncation(guide):
    app, client, chat, _ = guide
    short = make_post(client, "경계", "a" * 8000)
    long = make_post(client, "초과", "a" * 8000 + "TAIL")
    client.put("/api/study/profile", json={"goal": "exam"})
    rows = {r["id"]: r for r in client.get("/api/study/status").get_json()["notes"]}
    assert rows[short["id"]]["quiz_available"] is True
    assert rows[long["id"]]["quiz_available"] is True
    for post in (short, long):
        quiz = get_quiz(client, post)
        assert len(quiz["questions"]) == 3
        assert all(len(p) < 3200 for _, _, p in chat.of("quiz"))
    assert checks_in_db(app) == []


# --- 3차 B: 관심사 저장(G31)과 관심사 기준 전체 방향(G26) ---

def post_with(client, title, tags=(), body="본문 비밀 문장"):
    res = client.post("/api/posts", json={"title": title, "body": body, "tags": list(tags)})
    assert res.status_code == 201
    return res.get_json()


@needs_mongo
def test_g31_interests_save_independently_of_goal_cleanup_and_reject_invalid_without_change(guide):
    _, client, _, _ = guide
    client.put("/api/study/profile", json={"goal": "exam"})
    res = client.put("/api/study/interests", json={"interests": [
        {"name": "  네트워크 ", "keywords": ["TCP", " tcp ", "", "  ", "소켓"]},
        {"name": "운영체제", "keywords": []}]})
    assert res.status_code == 200
    saved = [{"name": "네트워크", "keywords": ["TCP", "소켓"]}, {"name": "운영체제", "keywords": []}]
    assert res.get_json() == {"interests": saved}  # 공백 정리, 빈 키워드·정규화 후 중복 키워드 제거
    assert client.get("/api/study/profile").get_json() == {"goal": "exam", "interests": saved}
    # 목적 저장은 관심사를 지우지 않는다
    client.put("/api/study/profile", json={"goal": "interview"})
    assert client.get("/api/study/profile").get_json() == {"goal": "interview", "interests": saved}
    bad = [
        {}, [], {"interests": "네트워크"}, {"interests": [], "x": 1},
        {"interests": [{"name": "", "keywords": []}]},
        {"interests": [{"name": "  ", "keywords": []}]},
        {"interests": [{"name": "네트워크", "keywords": []}, {"name": "ＮＥＴ", "keywords": []}, {"name": "net", "keywords": []}]},
        {"interests": [{"name": "A", "keywords": []}, {"name": " a ", "keywords": []}]},  # 정규화 후 중복 이름
        {"interests": [{"name": 1, "keywords": []}]},
        {"interests": [{"name": "A", "keywords": "TCP"}]},
        {"interests": [{"name": "A", "keywords": [1]}]},
        {"interests": [{"name": "A", "keywords": [], "x": 1}]},
        {"interests": ["A"]},
        {"interests": [{"name": "가" * 41, "keywords": []}]},
        {"interests": [{"name": "A", "keywords": ["가" * 31]}]},
        {"interests": [{"name": "A", "keywords": [f"k{i}" for i in range(11)]}]},
        {"interests": [{"name": f"관심사 {i}", "keywords": []} for i in range(13)]},
    ]
    for payload in bad:
        res = client.put("/api/study/interests", json=payload)
        assert res.status_code == 400 and "error" in res.get_json(), payload
        assert client.get("/api/study/profile").get_json() == {"goal": "interview", "interests": saved}, payload
    # 상한 그대로는 허용, 빈 목록으로 지우기도 허용
    full = [{"name": f"관심사 {i}", "keywords": [f"k{j}" for j in range(10)]} for i in range(12)]
    assert client.put("/api/study/interests", json={"interests": full}).status_code == 200
    assert client.put("/api/study/interests", json={"interests": []}).get_json() == {"interests": []}
    assert client.get("/api/study/profile").get_json() == {"goal": "interview", "interests": []}


def srows(*items):
    return [{"id": i, "title": t, "status": st, "updated_after_check": False, "last_checked_at": None, "quiz_available": True, "score": 50}
            for i, t, st in items]


def test_g26_analysis_matches_by_normalized_tag_or_title_only_and_keeps_coverage_and_status_separate():
    from board.study import interest_analysis
    # rows는 study_status 결과처럼 복습 추천 순(다시 볼 것 → 미확인 → 최근 퀴즈 이해함)이다.
    rows = srows(("a", "TCP 3-way 핸드셰이크", "review"), ("e", "스레드", "review"), ("b", "ＵＤＰ 정리", "unchecked"),
                 ("d", "페이지 교체", "unchecked"), ("f", "요리", "unchecked"), ("g", "네트워크 계층", "unchecked"),
                 ("h", "라우팅", "unchecked"), ("c", "소켓 API", "checked"))
    tags = {"a": ["네트워크"], "b": [], "c": ["Network"], "d": ["OS"], "e": ["운영체제", "동시성"], "f": [], "g": [],
            "h": ["  네트워크  "]}
    interests = [{"name": "네트워크", "keywords": ["udp", "Network", "QUIC"]},
                 {"name": "운영체제", "keywords": ["os", "스레드"]},
                 {"name": "보안", "keywords": []}]
    result = interest_analysis(interests, rows, tags)
    assert set(result) == {"interests", "unmatched_count"}
    net, os_, sec = result["interests"]
    assert net["name"] == "네트워크" and net["terms"] == ["네트워크", "udp", "Network", "QUIC"]
    # 태그 일치(정규화: NFKC·소문자·공백) 또는 제목 포함만. 의미가 비슷해도(라우팅) 문자열이 맞지 않으면 넣지 않는다.
    assert [(n["id"], n["match"]) for n in net["notes"]] == [
        ("a", [{"term": "네트워크", "by": "tag"}]),
        ("b", [{"term": "udp", "by": "title"}]),
        ("g", [{"term": "네트워크", "by": "title"}]),
        ("h", [{"term": "네트워크", "by": "tag"}]),
        ("c", [{"term": "Network", "by": "tag"}]),
    ]
    assert net["status_counts"] == {"review": 1, "unchecked": 3, "checked": 1}
    assert net["uncovered_terms"] == ["QUIC"]
    assert [r["id"] for r in net["review"]] == ["a", "b", "g"]  # 다시 볼 것 → 미확인 순 앞 3개, 이해함 제외
    assert all(set(n) == {"id", "title", "status", "score", "updated_after_check", "match"} for n in net["notes"] + net["review"])
    assert [n["id"] for n in os_["notes"]] == ["e", "d"]  # 한 노트가 여러 용어(태그 운영체제·제목 스레드)에 맞아도 한 번
    assert os_["notes"][0]["match"] == [{"term": "운영체제", "by": "tag"}, {"term": "스레드", "by": "title"}]
    assert sec["notes"] == [] and sec["uncovered_terms"] == ["보안"] and sec["review"] == []
    assert sec["status_counts"] == {"review": 0, "unchecked": 0, "checked": 0}
    assert result["unmatched_count"] == 1  # f만 어느 관심사에도 들지 않음(h는 태그 공백 정리 후 일치)
    flat = json.dumps(result, ensure_ascii=False)
    for word in ("percent", "sufficient", "%"):
        assert word not in flat
    assert all(set(i) == {"name", "terms", "notes", "status_counts", "uncovered_terms", "review"} for i in result["interests"])  # 관심사 단위 점수 없음
    assert {n["score"] for i in result["interests"] for n in i["notes"]} == {50}  # 노트 학습 점수만 그대로 전한다
    # 같은 노트가 여러 관심사에 들 수 있다
    both = interest_analysis([{"name": "A", "keywords": []}, {"name": "B", "keywords": []}],
                             srows(("x", "A와 B", "unchecked")), {"x": []})
    assert [len(i["notes"]) for i in both["interests"]] == [1, 1] and both["unmatched_count"] == 0


@needs_mongo
def test_g26_direction_without_interests_does_not_call_llm_and_works_without_goal(guide):
    _, client, chat, _ = guide
    post_with(client, "TCP")
    res = client.get("/api/study/direction")
    assert res.status_code == 200
    assert res.get_json() == {"goal": None, "interests": [], "unmatched_count": 1, "new_topics": []}
    assert chat.of("direction") == []


@needs_mongo
def test_g26_direction_sends_only_goal_terms_and_status_summary_and_returns_validated_topics(guide):
    app, client, chat, _ = guide
    tcp = post_with(client, "TCP", ["네트워크"], body="본문 비밀 문장")
    post_with(client, "요리", body="요리 본문 비밀")
    client.put("/api/study/profile", json={"goal": "interview"})
    client.put("/api/study/interests", json={"interests": [{"name": "네트워크", "keywords": ["QUIC"]},
                                                          {"name": "보안", "keywords": []}]})
    app.extensions["study_store"].add_check({"post_id": tcp["id"], "goal": "interview", "question": "질문 비밀",
                                             "answer": "답 비밀", "verdict": "not_yet", "feedback": "피드백 비밀"})
    body = client.get("/api/study/direction").get_json()
    assert set(body) == {"goal", "interests", "unmatched_count", "new_topics"}
    assert body["goal"] == "interview" and body["unmatched_count"] == 1
    assert [i["name"] for i in body["interests"]] == ["네트워크", "보안"]
    assert body["interests"][0]["status_counts"] == {"review": 1, "unchecked": 0, "checked": 0}
    assert body["interests"][0]["review"][0]["id"] == tcp["id"]
    assert body["new_topics"] == [{"interest": "네트워크", "topic": "흐름 제어", "reason": "TCP 다음 단계"}]
    [(_, instruction, prompt)] = chat.of("direction")
    assert "기술 면접" in prompt and "네트워크" in prompt and "QUIC" in prompt and "TCP" in prompt and "보안" in prompt
    assert "비밀" not in prompt and "비밀" not in instruction and "요리" not in prompt  # 관심사 밖 노트 제목도 넣지 않는다
    assert "점수" in instruction and "JSON" in instruction


@needs_mongo
def test_g26_direction_invalid_or_failed_topics_keep_deterministic_analysis(guide):
    _, client, chat, _ = guide
    post_with(client, "TCP", ["네트워크"])
    client.put("/api/study/interests", json={"interests": [{"name": "네트워크", "keywords": []}]})
    good = client.get("/api/study/direction").get_json()
    item = {"interest": "네트워크", "topic": "흐름 제어", "reason": "이유"}
    broken = [
        RuntimeError("LLM 실패"), "JSON 아님", json.dumps([item]), json.dumps({"new_topics": [item], "x": 1}),
        json.dumps({"new_topics": [{**item, "interest": "보안"}]}),  # 입력에 없는 관심사
        json.dumps({"new_topics": [{**item, "topic": "가" * 61}]}), json.dumps({"new_topics": [{**item, "reason": "가" * 121}]}),
        json.dumps({"new_topics": [{**item, "topic": " "}]}), json.dumps({"new_topics": [{**item, "extra": 1}]}),
        json.dumps({"new_topics": [item, item, item]}),  # 관심사당 2개 초과
        json.dumps({"new_topics": [{**item, "topic": 1}]}), json.dumps({"new_topics": "흐름 제어"}),
    ]
    for reply in broken:
        chat.replies["direction"] = reply
        res = client.get("/api/study/direction")
        assert res.status_code == 200, reply
        body = res.get_json()
        assert body["new_topics"] == [] and body["topics_error"], reply
        assert body["interests"] == good["interests"] and body["unmatched_count"] == good["unmatched_count"]
    chat.replies["direction"] = json.dumps({"new_topics": []})  # 0개는 허용
    body = client.get("/api/study/direction").get_json()
    assert body["new_topics"] == [] and "topics_error" not in body


def test_g26_direction_without_llm_keeps_analysis_and_reports_topics_error(tmp_path):
    if not TEST_MONGO_URI:
        pytest.skip("TEST_MONGO_URI 미설정")
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True})
    try:
        client = app.test_client()
        post_with(client, "TCP", ["네트워크"])
        client.put("/api/study/interests", json={"interests": [{"name": "네트워크", "keywords": []}]})
        res = client.get("/api/study/direction")
        assert res.status_code == 200
        body = res.get_json()
        assert len(body["interests"][0]["notes"]) == 1 and body["new_topics"] == [] and body["topics_error"]
    finally:
        app.extensions["mongo_client"].drop_database(db_name)
        app.extensions["mongo_client"].close()


@needs_mongo
def test_p1_saved_note_version_round_trips_through_store_into_status(guide):
    """검토 P1: 기록의 note_version이 StudyStore에서 빠지면 지문 비교 대신 시각 비교로 떨어진다."""
    app, client, _, _ = guide
    body = "# 연결\n\nSYN → SYN-ACK → ACK"
    tcp = make_post(client, "TCP", body)
    client.put("/api/study/profile", json={"goal": "interview"})
    assert client.post("/api/study/checks", json=answer_payload(get_quiz(client, tcp))).status_code == 201
    [check] = app.extensions["study_store"].list_checks("interview")
    assert isinstance(check.get("note_version"), str)

    def edited():
        [row] = client.get("/api/study/status").get_json()["notes"]
        return row["updated_after_check"]

    assert edited() is False
    assert client.put(f"/api/posts/{tcp['id']}", json={"title": "TCP", "body": body, "tags": ["태그만"]}).status_code == 200
    assert edited() is False  # 태그만 바뀌면 퀴즈 범위(제목·본문)는 그대로다
    assert client.put(f"/api/posts/{tcp['id']}", json={"title": "TCP", "body": body + "\n\n추가", "tags": []}).status_code == 200
    assert edited() is True
    assert client.put(f"/api/posts/{tcp['id']}", json={"title": "TCP", "body": body, "tags": []}).status_code == 200
    assert edited() is False  # 본문을 되돌리면 확인한 내용과 같다


@needs_mongo
def test_p1_legacy_check_without_note_version_still_uses_time_fallback(guide):
    app, client, _, _ = guide
    tcp = make_post(client, "TCP")
    client.put("/api/study/profile", json={"goal": "interview"})
    app.extensions["study_store"].add_check({"post_id": tcp["id"], "goal": "interview", "question": "q", "answer": "a",
                                             "verdict": "understood", "feedback": "f"})
    [check] = app.extensions["study_store"].list_checks("interview")
    assert "note_version" not in check
    assert client.get("/api/study/status").get_json()["notes"][0]["updated_after_check"] is False
    client.put(f"/api/posts/{tcp['id']}", json={"title": "TCP", "body": "고친 본문", "tags": []})
    assert client.get("/api/study/status").get_json()["notes"][0]["updated_after_check"] is True


# --- 3차: 개념 상세·관련 추천 (G23~G25) ---

from board.study import related_notes  # noqa: E402


def srow(post_id, status="unchecked", edited=False, score=50):
    return {"id": post_id, "title": f"노트 {post_id}", "status": status, "last_checked_at": None,
            "updated_after_check": edited, "quiz_available": True, "score": score}


def test_g23_related_candidates_are_shared_tag_or_linked_sorted_by_status_evidence_order():
    # status 행은 이미 복습 추천 순(상태 → created_at 최신 → id)이다.
    rows = [srow("r1", "review"), srow("me", "review"), srow("r2", "review"), srow("u1"), srow("u2"), srow("c1", "checked"),
            srow("x", "review")]
    tags = {"me": ["RAG", "DB"], "r1": ["RAG"], "r2": ["DB", "RAG"], "u1": [], "u2": ["db"], "c1": ["RAG"], "x": ["기타"]}
    links = [{"source": "u1", "target": "me", "score": 0.9}, {"source": "r2", "target": "me", "score": 0.85},
             {"source": "x", "target": "u2", "score": 0.95}]
    result = related_notes("me", rows, tags, links)
    assert [r["id"] for r in result] == ["r2", "r1", "u1", "c1"]  # 자신·후보 아닌 x·u2(대소문자 다른 태그) 제외
    assert result[0] == {"id": "r2", "title": "노트 r2", "status": "review", "score": 50, "updated_after_check": False,
                         "shared_tags": ["RAG", "DB"], "linked": True}
    assert result[1]["shared_tags"] == ["RAG"] and result[1]["linked"] is False
    assert result[2]["shared_tags"] == [] and result[2]["linked"] is True


def test_g23_related_limit_is_five_and_tags_only_without_links():
    rows = [srow(f"n{i}") for i in range(8)] + [srow("me")]
    tags = {**{f"n{i}": ["T"] for i in range(8)}, "me": ["T"]}
    result = related_notes("me", rows, tags, None)
    assert [r["id"] for r in result] == [f"n{i}" for i in range(5)]
    assert all(r["linked"] is False for r in result)
    assert related_notes("me", [srow("me")], {"me": []}, []) == []


CHECK_KEYS = {"id", "question", "question_html", "answer", "verdict", "feedback_html", "created_at", "same_version"}


@needs_mongo
def test_g24_concept_api_returns_concept_recent_checks_of_goal_related_and_links_flag(guide):
    app, client, chat, _ = guide
    assert client.get(f"/api/study/concepts/{MISSING_ID}").status_code == 404
    assert client.get("/api/study/concepts/not-an-id").status_code == 404
    body = "# 연결\n\nSYN → SYN-ACK → ACK"
    tcp = client.post("/api/posts", json={"title": "TCP", "body": body, "tags": ["RAG"]}).get_json()
    sock = client.post("/api/posts", json={"title": "소켓", "body": "소켓 본문", "tags": ["RAG"]}).get_json()
    empty = client.get(f"/api/study/concepts/{tcp['id']}").get_json()
    assert empty["goal"] is None and empty["checks"] == []  # 목적 미설정이면 빈 목록

    client.put("/api/study/profile", json={"goal": "interview"})
    store = app.extensions["study_store"]
    store.add_check({"post_id": tcp["id"], "goal": "interview", "question": "옛 질문", "answer": "a", "verdict": "partial",
                     "feedback": "f"})  # note_version 없는 이전 기록
    store.add_check({"post_id": tcp["id"], "goal": "exam", "question": "다른 목적", "answer": "a", "verdict": "understood",
                     "feedback": "f"})
    for i in range(5):
        chat.replies["quiz"] = f"질문 {i}"
        assert client.post("/api/study/checks", json=answer_payload(get_quiz(client, tcp), answer=f"답 {i}")).status_code == 201
    client.put(f"/api/posts/{tcp['id']}", json={"title": "TCP", "body": body + "\n\n추가", "tags": ["RAG"]})
    chat.replies["quiz"] = "질문 5"
    assert client.post("/api/study/checks", json=answer_payload(get_quiz(client, tcp), answer="답 5")).status_code == 201

    data = client.get(f"/api/study/concepts/{tcp['id']}").get_json()
    assert data["link_min_score"] == 0.77  # 관련 그래프의 점수→반경 변환 기준
    assert set(data) == {"goal", "concept", "checks", "related", "links_available", "link_min_score", "sections", "score", "questions", "neighbors"}
    assert data["goal"] == "interview"
    assert data["concept"] == {"id": tcp["id"], "title": "TCP", "tags": ["RAG"], "status": "review",
                               "last_checked_at": data["checks"][0]["created_at"], "updated_after_check": False,
                               "quiz_available": True, "score": 45}  # 현재 버전 질문 5(partial) 하나: 50+10−15
    assert [c["question"] for c in data["checks"]] == ["질문 5", "질문 4", "질문 3", "질문 2", "질문 1"]  # 최신 5개
    assert all(set(c) == CHECK_KEYS | {"section"} for c in data["checks"])
    assert all(c["section"] == {"index": 0, "total": 1, "title": "연결"} for c in data["checks"])
    assert [c["same_version"] for c in data["checks"]] == [True, False, False, False, False]
    assert data["checks"][0]["answer"] == "답 5" and data["checks"][0]["feedback_html"] == "<p>ACK 단계가 빠졌다.</p>\n"
    assert data["links_available"] is True
    assert [r["id"] for r in data["related"]] == [sock["id"]]
    assert data["related"][0]["shared_tags"] == ["RAG"]

    # 이전 기록만 남은 노트: same_version은 알 수 없음(null), 다른 목적 기록은 빠진다.
    other = client.post("/api/posts", json={"title": "옛 노트", "body": "본문", "tags": []}).get_json()
    store.add_check({"post_id": other["id"], "goal": "interview", "question": "q", "answer": "a", "verdict": "understood",
                     "feedback": "f"})
    store.add_check({"post_id": other["id"], "goal": "exam", "question": "x", "answer": "a", "verdict": "understood",
                     "feedback": "f"})
    old = client.get(f"/api/study/concepts/{other['id']}").get_json()
    assert [(c["question"], c["same_version"]) for c in old["checks"]] == [("q", None)]


@needs_mongo
def test_g24_concept_title_status_and_same_version_come_from_one_snapshot_when_note_changes_mid_request(guide):
    """한 요청 안에서 노트를 두 번 읽는 사이 제목·본문이 바뀌어도, 보이는 노트와 지문 비교가 같은 스냅샷이어야 한다."""
    app, client, chat, _ = guide
    client.put("/api/study/profile", json={"goal": "interview"})
    tcp = client.post("/api/posts", json={"title": "A", "body": "본문 A", "tags": []}).get_json()
    assert client.post("/api/study/checks", json=answer_payload(get_quiz(client, tcp))).status_code == 201
    store = app.extensions["post_store"]
    original = store.list_for_study

    def changed_between_reads():  # 첫 읽기 뒤, 상태 목록 읽기 전에 다른 요청이 노트를 고친 상황
        store.update(tcp["id"], {"title": "B", "body": "본문 B", "tags": []})
        return original()

    store.list_for_study = changed_between_reads
    try:
        data = client.get(f"/api/study/concepts/{tcp['id']}").get_json()
    finally:
        store.list_for_study = original
    assert data["concept"]["title"] == "B" and data["concept"]["updated_after_check"] is True
    assert [c["same_version"] for c in data["checks"]] == [False]


@needs_mongo
def test_g24_concept_api_without_rag_uses_tags_only(tmp_path):
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True})
    try:
        client = app.test_client()
        a = client.post("/api/posts", json={"title": "A", "body": "a", "tags": ["T"]}).get_json()
        client.post("/api/posts", json={"title": "B", "body": "b", "tags": []})
        data = client.get(f"/api/study/concepts/{a['id']}").get_json()
        assert data["links_available"] is False and data["related"] == [] and data["neighbors"] == []
    finally:
        app.extensions["mongo_client"].drop_database(db_name)
        app.extensions["mongo_client"].close()


@needs_mongo
def test_g25_ai_related_topics_use_title_tags_goal_only_and_return_plain_items(guide):
    _, client, chat, _ = guide
    assert client.post(f"/api/study/concepts/{MISSING_ID}/related-topics").status_code == 404
    tcp = client.post("/api/posts", json={"title": "TCP", "body": "본문 비밀", "tags": ["네트워크"]}).get_json()
    res = client.post(f"/api/study/concepts/{tcp['id']}/related-topics")  # 목적 미설정도 허용
    assert res.status_code == 200
    assert res.get_json() == {"items": [{"topic": "흐름 제어", "reason": "TCP 다음 단계"}]}
    client.put("/api/study/profile", json={"goal": "exam"})
    client.post(f"/api/study/concepts/{tcp['id']}/related-topics")
    (_, i1, p1), (_, _, p2) = chat.of("topics")
    assert "미설정" in p1 and "시험" in p2
    for prompt in (p1, p2):
        assert "TCP" in prompt and "네트워크" in prompt and "비밀" not in prompt
    assert "노트" in i1 and "링크" in i1


@needs_mongo
@pytest.mark.parametrize("reply", [RuntimeError("LLM 실패"), "JSON 아님", json.dumps({"items": []}),
                                   json.dumps({"items": [{"topic": "t", "reason": "r"}] * 4}),
                                   json.dumps({"items": [{"topic": "t" * 61, "reason": "r"}]}),
                                   json.dumps({"items": [{"topic": "t", "reason": "r" * 121}]}),
                                   json.dumps({"items": [{"topic": "t", "reason": "r", "url": "x"}]}),
                                   json.dumps({"items": [{"topic": " ", "reason": "r"}]}),
                                   json.dumps([{"topic": "t", "reason": "r"}])])
def test_g25_ai_related_topics_bad_output_is_503(guide, reply):
    _, client, chat, _ = guide
    tcp = make_post(client)
    chat.replies["topics"] = reply
    res = client.post(f"/api/study/concepts/{tcp['id']}/related-topics")
    assert res.status_code == 503 and "error" in res.get_json()


@needs_mongo
def test_long_quiz_balanced_sections_and_bounded_prompts(guide):
    app, client, chat, _ = guide
    body = "\n".join(f"## 구간 {i}\n" + (f"고유내용{i} 문장입니다. " * 220) for i in range(8))
    post = make_post(client, "긴 노트", body)
    client.put("/api/study/profile", json={"goal": "exam"})
    assert client.get("/api/study/status").get_json()["notes"][0]["quiz_available"] is True
    first = get_quiz(client, post)
    assert len(first["questions"]) == 3
    assert len({q["section"]["index"] for q in first["questions"]}) == 3
    assert all(len(p) < 3200 for _, _, p in chat.of("quiz"))
    seen = {q["section"]["index"] for q in first["questions"]}
    for _ in range(10):
        seen.update(q["section"]["index"] for q in get_quiz(client, post)["questions"])
    assert seen == set(range(first["questions"][0]["section"]["total"]))
    q = first["questions"][0]
    assert client.post("/api/study/checks", json=answer_payload({"post": first["post"], **q})).status_code == 201
    assert len(checks_in_db(app)) == 1
    assert "고유내용" in chat.of("judge")[-1][2] and len(chat.of("judge")[-1][2]) < 3500


def test_section_parser_heading_code_and_fallback():
    from board.study import quiz_sections
    body = "서론 끝.\n## A\n첫 부분.\n```md\n# 코드 헤딩 아님\n```\n### 빈 헤딩\n## B\n끝 문장입니다."
    parts = quiz_sections(body)
    assert "# 코드 헤딩 아님" in "".join(parts)
    assert "끝 문장입니다." in parts[-1]
    assert all(len(part) <= 2400 for part in parts)
    fallback = quiz_sections("문장입니다. " * 1800 + "마지막 문장입니다.")
    assert len(fallback) > 1 and "마지막 문장입니다." in fallback[-1]
    assert all(len(part) <= 2400 for part in fallback)


def test_quiz_sections_preserve_every_character_including_blank_heading_and_trailing_space():
    from board.study import quiz_sections
    body = " \n# 첫 장\n\n## 빈 장\n\n## 다음 장\n" + "내용. \n" * 800 + " \n"
    parts = quiz_sections(body)
    assert "".join(parts) == body
    assert all(len(part) <= 2400 for part in parts)


def test_quiz_sections_ignore_heading_inside_fence_with_shorter_and_invalid_closer():
    from board.study import quiz_sections
    body = "# 시작\n````md\n# 코드\n```\n## 여전히 코드\n````not-a-closer\n### 여전히 코드\n````\n## 진짜 장\n설명"
    parts = quiz_sections(body)
    assert "".join(parts) == body
    assert len(parts) == 2
    assert "여전히 코드" in parts[0]
    assert parts[1].startswith("## 진짜 장")


def test_quiz_sections_do_not_make_a_question_from_whitespace_only_preface():
    from board.study import quiz_sections
    body = "  \n\n# 첫 장\n실제 내용"
    parts = quiz_sections(body)
    assert "".join(parts) == body
    assert len(parts) == 1
    assert parts[0].strip().startswith("# 첫 장")


def test_quiz_sections_do_not_make_a_question_from_empty_heading():
    from board.study import quiz_sections
    body = "# 빈 장\n\n## 다음 장\n내용 A\n# 마지막 장\n내용 B"
    parts = quiz_sections(body)
    assert "".join(parts) == body
    assert len(parts) == 2
    assert "내용 A" in parts[0] and "내용 B" in parts[1]
    from board.study import section_title
    assert section_title(parts[0]) == "다음 장"


@needs_mongo
def test_long_quiz_section_token_tamper_revision_goal_and_failure(guide):
    app, client, chat, _ = guide
    post = make_post(client, "긴 글", "# A\n" + "하나. " * 500 + "\n# B\n" + "둘. " * 500)
    client.put("/api/study/profile", json={"goal": "interview"})
    quiz = get_quiz(client, post)
    assert len(quiz["questions"]) > 1
    q = quiz["questions"][1]
    base = answer_payload({"post": quiz["post"], **q}, section_index=q["section"]["index"])
    for payload in ({**base, "question": "바꾼 질문"}, {**base, "quiz_token": quiz["questions"][0]["quiz_token"]},
                    {**base, "quiz_token": q["quiz_token"] + "x"}):
        assert client.post("/api/study/checks", json=payload).status_code == 400
    assert chat.of("judge") == [] and checks_in_db(app) == []
    client.put("/api/study/profile", json={"goal": "exam"})
    assert client.post("/api/study/checks", json=base).status_code == 400
    client.put("/api/study/profile", json={"goal": "interview"})
    client.put(f"/api/posts/{post['id']}", json={"title": "긴 글", "body": "# A\n수정\n# B\n둘", "tags": []})
    assert client.post("/api/study/checks", json=base).status_code == 409
    chat.replies["quiz"] = RuntimeError("생성 실패")
    assert client.post("/api/study/quiz", json={"post_id": post["id"]}).status_code == 503
    assert checks_in_db(app) == []


@needs_mongo
def test_section_zero_requires_explicit_index_and_judges_only_its_section(guide):
    app, client, chat, _ = guide
    post = make_post(client, "구간", "# 첫 구간\n첫 내용\n# 두 번째 구간\n둘째 내용")
    client.put("/api/study/profile", json={"goal": "interview"})
    quiz = get_quiz(client, post)
    first = quiz["questions"][0]
    payload = answer_payload({"post": quiz["post"], **first})
    assert first["section"]["index"] == 0
    assert client.post("/api/study/checks", json={k: v for k, v in payload.items() if k != "section_index"}).status_code == 400
    assert checks_in_db(app) == [] and chat.of("judge") == []
    assert client.post("/api/study/checks", json={**payload, "section_index": 0}).status_code == 201
    assert "둘째 내용" not in chat.of("judge")[-1][2]


@needs_mongo
def test_completed_quiz_check_retains_its_section_in_recent_evidence(guide):
    app, client, chat, _ = guide
    post = make_post(client, "범위", "# 앞부분\n상세 A\n# 뒷부분\n상세 B")
    client.put("/api/study/profile", json={"goal": "interview"})
    session = get_quiz(client, post)
    q = session["questions"][1]
    assert client.post("/api/study/checks", json=answer_payload({"post": session["post"], **q})).status_code == 201
    record = client.get(f"/api/study/concepts/{post['id']}").get_json()["checks"][0]
    assert record["section"] == q["section"]
    assert checks_in_db(app)[0]["section_index"] == q["section"]["index"]



# --- 개념 상세: 기록의 같은 질문에 다시 답하기(docs/CONCEPT_DETAIL_PLAN.md 재응답 계약) ---

def retry(client, post_id, check_id):
    return client.post(f"/api/study/concepts/{post_id}/checks/{check_id}/retry")


@needs_mongo
def test_retry_issues_new_token_for_recorded_question_and_updates_that_record(guide):
    app, client, chat, _ = guide
    post = make_post(client, "구간", "# 첫 구간\n첫 내용\n# 두 번째 구간\n둘째 내용")
    client.put("/api/study/profile", json={"goal": "interview"})
    session = get_quiz(client, post)
    q = session["questions"][1]
    assert client.post("/api/study/checks", json=answer_payload({"post": session["post"], **q}, answer="첫 답")).status_code == 201
    [old] = client.get(f"/api/study/concepts/{post['id']}").get_json()["checks"]
    assert isinstance(old["id"], str) and old["same_version"] is True

    res = retry(client, post["id"], old["id"])
    assert res.status_code == 200
    issued = res.get_json()
    assert set(issued) == {"post", "question", "question_html", "quiz_token", "section"}
    assert issued["post"] == {"id": post["id"], "title": "구간"}
    assert issued["question"] == q["question"] and issued["section"] == q["section"]
    assert len(chat.of("quiz")) == len(session["questions"])  # 같은 질문이라 퀴즈 LLM을 다시 부르지 않는다
    assert len(checks_in_db(app)) == 1  # 발급만으로는 기록하지 않는다

    chat.replies["judge"] = json.dumps({"verdict": "understood", "feedback": "이번엔 충분하다."})
    res = client.post("/api/study/checks", json=answer_payload(issued, answer="새 답"))
    assert res.status_code == 201 and res.get_json()["verdict"] == "understood"
    assert "둘째 내용" in chat.of("judge")[-1][2] and "첫 내용" not in chat.of("judge")[-1][2]  # 그 구간 원문으로 판단
    records = checks_in_db(app)
    assert [(r["answer"], r["verdict"]) for r in records] == [("새 답", "understood")]  # 같은 질문의 기록을 고친다
    data = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert [(c["question"], c["answer"], c["verdict"]) for c in data["checks"]] == [(q["question"], "새 답", "understood")]
    assert data["checks"][0]["id"] == old["id"]
    assert data["concept"]["status"] == "checked"  # 노트 상태는 마지막 제출 하나를 따른다


@needs_mongo
def test_retry_rejects_unknown_other_note_other_goal_changed_and_legacy_records_without_writing(guide):
    app, client, chat, _ = guide
    tcp = make_post(client, "TCP", "본문: SYN")
    udp = make_post(client, "UDP", "본문: 비연결")
    assert retry(client, tcp["id"], MISSING_ID).status_code == 400  # 목적 미설정
    client.put("/api/study/profile", json={"goal": "interview"})
    assert client.post("/api/study/checks", json=answer_payload(get_quiz(client, tcp))).status_code == 201
    [rec] = client.get(f"/api/study/concepts/{tcp['id']}").get_json()["checks"]
    store = app.extensions["study_store"]
    store.add_check({"post_id": tcp["id"], "goal": "interview", "question": "옛 질문", "answer": "a",
                     "verdict": "partial", "feedback": "f"})  # note_version 없는 이전 기록
    legacy = next(c for c in client.get(f"/api/study/concepts/{tcp['id']}").get_json()["checks"] if c["question"] == "옛 질문")
    before = len(checks_in_db(app))

    for bad in ("not-an-id", MISSING_ID):
        assert retry(client, tcp["id"], bad).status_code == 404
    assert retry(client, MISSING_ID, rec["id"]).status_code == 404
    assert retry(client, udp["id"], rec["id"]).status_code == 404  # 다른 노트의 기록
    client.put("/api/study/profile", json={"goal": "exam"})
    assert retry(client, tcp["id"], rec["id"]).status_code == 404  # 다른 목적의 기록
    client.put("/api/study/profile", json={"goal": "interview"})

    res = retry(client, tcp["id"], legacy["id"])
    assert res.status_code == 409 and "버전" in res.get_json()["error"]["message"]
    assert "새 퀴즈" in res.get_json()["error"]["message"]
    client.put(f"/api/posts/{tcp['id']}", json={"title": "TCP", "body": "본문: SYN 수정", "tags": []})
    res = retry(client, tcp["id"], rec["id"])
    assert res.status_code == 409 and "새 퀴즈" in res.get_json()["error"]["message"]
    assert len(checks_in_db(app)) == before and len(chat.of("judge")) == 1


@needs_mongo
def test_retry_token_keeps_existing_check_guards_for_tamper_and_note_change_during_answer(guide):
    app, client, chat, _ = guide
    post = make_post(client, "구간", "# 첫 구간\n첫 내용\n# 두 번째 구간\n둘째 내용")
    client.put("/api/study/profile", json={"goal": "interview"})
    session = get_quiz(client, post)
    q = session["questions"][1]
    assert client.post("/api/study/checks", json=answer_payload({"post": session["post"], **q})).status_code == 201
    [rec] = client.get(f"/api/study/concepts/{post['id']}").get_json()["checks"]
    issued = retry(client, post["id"], rec["id"]).get_json()
    base = answer_payload(issued)
    for payload in ({**base, "section_index": 0}, {**base, "question": "바꾼 질문"}):
        assert client.post("/api/study/checks", json=payload).status_code == 400
    client.put(f"/api/posts/{post['id']}", json={"title": "구간", "body": "# 첫 구간\n첫 내용\n# 두 번째 구간\n바뀐 내용", "tags": []})
    assert client.post("/api/study/checks", json=base).status_code == 409
    assert len(checks_in_db(app)) == 1 and len(chat.of("judge")) == 1


# --- 개념 상세 2차 레이아웃: 구간별 최근 판단·점수, 질문별 최근 시도, 직접 연결 노트(CONCEPT_DETAIL_PLAN 2차) ---

def rec(i, question, verdict, version="v1", section=None, at=None):
    doc = {"_id": f"c{i}", "question": question, "answer": f"답 {i}", "verdict": verdict, "feedback": f"피드백 {i}",
           "created_at": at or f"2026-12-{10 + i:02d}T00:00:00.000Z"}
    if version:
        doc["note_version"] = version
    if section is not None:
        doc.update(section_index=section, section_total=3, section_title=f"장 {section}")
    return doc


def test_board_score_uses_latest_verdict_per_section_of_current_version_only():
    from board.study import concept_board
    sections = ["# 장 0\n가\n", "# 장 1\n나\n", "# 장 2\n다\n"]  # quiz_sections처럼 이어 붙이면 원문이 된다
    checks = [rec(9, "새 질문", "understood", section=0), rec(8, "둘째", "not_yet", section=1),
              rec(7, "옛 버전", "understood", version="old", section=2), rec(6, "버전 없음", "understood", version=None, section=2),
              rec(5, "첫 질문", "partial", section=0)]  # 최신순
    board = concept_board(checks, sections, "v1")
    assert board["sections"] == [{"index": 0, "title": "장 0", "verdict": "understood", "heading": 0, "score": 55},
                                 {"index": 1, "title": "장 1", "verdict": "not_yet", "heading": 1, "score": 30},
                                 {"index": 2, "title": "장 2", "verdict": None, "heading": 2, "score": 50}]  # 다른 버전·버전 없는 기록은 빼고 미확인
    assert board["score"] == {"value": 45, "checked": 2, "total": 3}  # 0: 50+20−15=55, 1: 50+10−30=30, 2: 50
    assert concept_board([], sections, "v1")["score"] == {"value": 50, "checked": 0, "total": 3}


def test_board_shows_one_card_per_version_section_question_latest_only():
    from board.study import concept_board
    sections = ["# 장 0\n가\n", "# 장 1\n나\n"]
    checks = [rec(9, "흐름?", "understood", section=1), rec(8, "연결?", "not_yet", section=0),
              rec(7, "흐름?", "partial", section=1), rec(6, "흐름?", "not_yet", version="old", section=1)]
    questions = concept_board(checks, sections, "v1")["questions"]
    # 같은 버전의 중복 시도(c7)는 숨기고, 다른 버전의 같은 질문(c6)은 그 버전의 기록으로 따로 남는다
    assert [(q["question"], q["verdict"], q["id"]) for q in questions] == [
        ("흐름?", "understood", "c9"), ("연결?", "not_yet", "c8"), ("흐름?", "not_yet", "c6")]
    assert [q["same_version"] for q in questions] == [True, True, False] and questions[0]["section"]["index"] == 1
    assert all("attempts" not in q for q in questions)


def test_linked_notes_are_only_direct_content_links_of_the_concept():
    from board.study import linked_notes
    rows = [srow("me", "review"), srow("a", "checked"), srow("b"), srow("c", "review")]
    links = [{"source": "b", "target": "me", "score": 0.8}, {"source": "me", "target": "a", "score": 0.9},
             {"source": "b", "target": "c", "score": 0.95}]
    assert linked_notes("me", rows, links) == [
        {"id": "a", "title": "노트 a", "status": "checked", "updated_after_check": False, "score": 0.9, "learning_score": 50},
        {"id": "b", "title": "노트 b", "status": "unchecked", "updated_after_check": False, "score": 0.8, "learning_score": 50}]
    assert linked_notes("me", rows, None) == []


def test_linked_notes_carry_each_neighbors_learning_score_apart_from_link_score():
    # 개념 상세 그래프 점의 학습 온도: score(내용 유사도)와 섞지 않고 그 노트의 학습 점수를 따로 준다.
    from board.study import linked_notes
    rows = [srow("me", score=40), srow("a", score=12), srow("b", score=87)]
    links = [{"source": "me", "target": "a", "score": 0.9}, {"source": "b", "target": "me", "score": 0.8}]
    found = linked_notes("me", rows, links)
    assert [(n["id"], n["score"], n["learning_score"]) for n in found] == [("a", 0.9, 12), ("b", 0.8, 87)]


@needs_mongo
def test_concept_api_returns_board_score_and_neighbors_beyond_recent_five(guide):
    app, client, chat, _ = guide
    body = "# 앞\n가\n# 뒤\n나"
    post = make_post(client, "구간", body)
    other = make_post(client, "이웃", "이웃 본문")
    client.put("/api/study/profile", json={"goal": "interview"})
    session = get_quiz(client, post)
    q0 = next(q for q in session["questions"] if q["section"]["index"] == 0)
    for i in range(6):  # 같은 질문 재응답 6번: 기록 하나를 고치므로 카드도 하나
        issued = q0 if i == 0 else retry(client, post["id"], last).get_json()
        issued = {"post": session["post"], **issued} if i == 0 else issued
        assert client.post("/api/study/checks", json=answer_payload(issued, answer=f"답 {i}")).status_code == 201
        last = client.get(f"/api/study/concepts/{post['id']}").get_json()["checks"][0]["id"]
    data = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert len(data["checks"]) == 1 and len(list(app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["study_checks"].find())) == 1
    assert [s["verdict"] for s in data["sections"]] == ["partial", None]
    assert data["score"] == {"value": 47.5, "checked": 1, "total": 2}  # 앞 50+10−15, 뒤 50
    [card] = data["questions"]
    assert card["answer"] == "답 5" and "attempts" not in card
    assert [n["id"] for n in data["neighbors"]] == [other["id"]]

    client.put(f"/api/posts/{post['id']}", json={"title": "구간", "body": body + "\n추가", "tags": []})
    data = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert data["score"] == {"value": 50, "checked": 0, "total": 2}  # 바뀐 노트는 50에서 다시
    assert data["questions"][0]["same_version"] is False
    client.put("/api/study/profile", json={"goal": "exam"})
    data = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert data["questions"] == [] and data["score"]["checked"] == 0 and data["score"]["value"] == 50


# --- 4차: 구간 → 노트 보기의 헤딩 위치 ---

def test_section_heading_index_matches_rendered_heading_order():
    """각 구간의 heading은 노트 보기 렌더링 결과(h1~h6 문서 순서)에서 그 구간이 속한 헤딩의 순번이다.
    헤딩 없는 머리말은 None(노트 맨 위), 큰 구간이 나뉜 뒷조각은 부모 헤딩, 펜스·수식 안 `#`은 헤딩이 아니다."""
    import re as _re
    from board.rendering import render_markdown
    from board.study import concept_board, quiz_sections
    body = ("머리말 문단\n\n# 첫 장\n```\n# 코드 안 주석\n```\n내용 A\n\n> # 인용 속 헤딩\n\n"
            "설정 헤딩\n=====\n\n## 빈 장\n## 둘째 장\n" + "긴 문장입니다. " * 400 + "\n# 셋째 장\r\n끝\r\n")
    sections = quiz_sections(body)
    rows = concept_board([], sections, "v")["sections"]
    rendered = [_re.sub(r"<[^>]+>", "", h) for h in _re.findall(r"<h[1-6][^>]*>(.*?)</h[1-6]>", render_markdown(body))]
    assert rendered == ["첫 장", "인용 속 헤딩", "설정 헤딩", "빈 장", "둘째 장", "셋째 장"]
    names = [None if r["heading"] is None else rendered[r["heading"]] for r in rows]
    assert names[0] is None  # 헤딩 없는 머리말
    assert names[1] == "첫 장"
    assert names[2] == "둘째 장"  # 빈 장과 합쳐진 구간은 실제 내용 직전 헤딩(구간 제목과 같다)
    assert rows[2]["title"] == "둘째 장"
    assert len(rows) > 4 and set(names[3:-1]) == {"둘째 장"}  # 나뉜 뒷조각은 부모 헤딩
    assert names[-1] == "셋째 장"


# --- 5차: 함께 알면 좋은 개념에서 이미 노트로 정리된 개념 제외 ---

def test_known_topic_filter_normalizes_and_uses_containment_only_for_titles_of_three_or_more_chars():
    from board.study import exclude_known_topics
    item = lambda t: {"topic": t, "reason": "r"}
    titles = ["TCP", "DB", "흐름-제어", "C", "운영체제 스케줄링"]
    kept = exclude_known_topics([item(t) for t in [
        "흐름 제어",        # 공백·구두점 정규화 후 같은 제목 → 제외
        "tcp",             # 대소문자만 다름 → 제외
        "TCP 혼잡 제어",    # 3자 이상 노트 제목(tcp)을 포함 → 제외
        "스케줄링",         # 추천이 노트 제목에 포함(3자 이상) → 제외
        "D.B",             # 2자 제목과 정규화 후 같음 → 제외
        "DB 인덱스",        # 2자 제목은 포함 판정에 쓰지 않음 → 유지
        "캐시",             # 추천 자체가 2자: 노트 제목에 포함 판정하지 않음 → 유지
        "QUIC",            # 1자 제목 'C'가 들어 있어도 유지
    ]], titles)
    assert [i["topic"] for i in kept] == ["DB 인덱스", "캐시", "QUIC"]
    assert exclude_known_topics([item("흐름 제어")], []) == [item("흐름 제어")]


@needs_mongo
def test_related_topics_prompt_lists_existing_titles_and_server_removes_known_topics(guide):
    _, client, chat, _ = guide
    tcp = client.post("/api/posts", json={"title": "TCP", "body": "본문 비밀", "tags": ["네트워크"]}).get_json()
    client.post("/api/posts", json={"title": "흐름 제어", "body": "다른 본문 비밀", "tags": []})
    chat.replies["topics"] = json.dumps({"items": [{"topic": "흐름제어", "reason": "이미 있음"},
                                                   {"topic": "혼잡 제어", "reason": "다음 단계"}]}, ensure_ascii=False)
    res = client.post(f"/api/study/concepts/{tcp['id']}/related-topics")
    assert res.status_code == 200 and res.get_json() == {"items": [{"topic": "혼잡 제어", "reason": "다음 단계"}]}
    (_, instruction, prompt), = chat.of("topics")
    assert "이미 노트로 정리된" in instruction
    assert "기존 노트 제목" in prompt and "흐름 제어" in prompt and "TCP" in prompt and "비밀" not in prompt

    chat.replies["topics"] = json.dumps({"items": [{"topic": "TCP", "reason": "x"}]})
    res = client.post(f"/api/study/concepts/{tcp['id']}/related-topics")
    assert res.status_code == 200 and res.get_json() == {"items": []}  # 모두 걸러지면 빈 목록(실패 아님)


def test_related_topics_prompt_caps_existing_titles():
    from board.study import KNOWN_TITLE_LIMIT, StudyGuide

    class Chat:
        def generate(self, instruction, prompt):
            self.prompt = prompt
            return json.dumps({"items": [{"topic": "새 개념", "reason": "r"}]}, ensure_ascii=False)

    chat = Chat()
    titles = ["현재 노트"] + [f"노트 {i}" for i in range(KNOWN_TITLE_LIMIT + 20)]
    StudyGuide(chat).related_topics("exam", "현재 노트", [], titles)
    sent = json.loads(chat.prompt.split("기존 노트 제목(JSON): ")[1].split("\n")[0])
    assert len(sent) == KNOWN_TITLE_LIMIT and sent[0] == "현재 노트"
