"""학습 목적 없는 단일 모드(2026-12-16 사용자 확정): 목적 선택 없이 퀴즈·답변·재응답·점수가 동작하고,
기존 interview 기록(질문·답·판단·점수)을 재퀴즈 없이 이어받는다. exam/expand 기록은 점수·상태·화면에 섞지 않는다.
가짜 LLM과 임시 MongoDB DB만 쓴다."""
from board.study import note_version, quiz_sections
from tests.test_study import answer_payload, guide, make_post, needs_mongo, retry  # noqa: F401 (guide는 fixture)

TWO = "# 앞\n가\n\n# 뒤\n나\n"


def _db(app):
    return app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]


def _record(post, question, verdict, goal, section=0, created_at=None):
    """이전 화면에서 저장된 것과 같은 모양의 기록(현재 노트 버전·구간 포함)."""
    from datetime import datetime, timezone
    return {"post_id": post["id"], "goal": goal, "question": question, "answer": "옛 답", "verdict": verdict,
            "feedback": "옛 피드백", "note_version": note_version(post["title"], TWO), "section_index": section,
            "section_total": len(quiz_sections(TWO)), "section_title": "앞",
            "created_at": created_at or datetime(2026, 12, 10, tzinfo=timezone.utc)}


@needs_mongo
def test_quiz_answer_and_status_work_without_any_saved_goal(guide):
    app, client, chat, _ = guide
    post = make_post(client, "TCP", TWO)
    res = client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": 0})
    assert res.status_code == 200, res.get_json()
    quiz = res.get_json()
    res = client.post("/api/study/checks", json=answer_payload(quiz))
    assert res.status_code == 201, res.get_json()
    status = client.get("/api/study/status").get_json()
    assert "goal" not in status
    [row] = status["notes"]
    assert row["status"] == "review" and row["score"] == (35 + 50) / 2  # partial: 50 − 15


@needs_mongo
def test_existing_interview_records_carry_over_and_other_goals_never_mix_even_if_profile_goal_differs(guide):
    app, client, chat, _ = guide
    from datetime import datetime, timezone
    post = make_post(client, "TCP", TWO)
    db = _db(app)
    db["study_profile"].insert_one({"_id": "default", "goal": "exam"})  # 남은 옛 목적 값은 무시한다
    db["study_checks"].insert_many([
        _record(post, "옛 면접 질문", "understood", "interview"),
        # 더 최근인 다른 목적 기록이 있어도 상태·점수·기록 화면에 쓰지 않는다
        _record(post, "시험 질문", "not_yet", "exam", created_at=datetime(2026, 12, 12, tzinfo=timezone.utc)),
        _record(post, "확장 질문", "not_yet", "expand", section=1, created_at=datetime(2026, 12, 12, tzinfo=timezone.utc)),
    ])
    [row] = client.get("/api/study/status").get_json()["notes"]
    assert row["status"] == "checked" and row["score"] == (60 + 50) / 2
    concept = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert "goal" not in concept
    assert [q["question"] for q in concept["questions"]] == ["옛 면접 질문"]
    assert concept["score"]["value"] == 55


@needs_mongo
def test_reanswering_carried_interview_question_updates_that_record_without_second_bonus(guide):
    app, client, chat, _ = guide
    post = make_post(client, "TCP", TWO)
    db = _db(app)
    check_id = db["study_checks"].insert_one(_record(post, "옛 면접 질문", "not_yet", "interview")).inserted_id
    reissued = retry(client, post["id"], str(check_id))
    assert reissued.status_code == 200, reissued.get_json()
    chat.replies["judge"] = '{"verdict": "understood", "feedback": "좋다."}'
    assert client.post("/api/study/checks", json=answer_payload(reissued.get_json())).status_code == 201
    docs = list(db["study_checks"].find({"question": "옛 면접 질문"}))
    assert len(docs) == 1 and docs[0]["verdict"] == "understood" and docs[0]["goal"] == "interview"
    [row] = client.get("/api/study/status").get_json()["notes"]
    assert row["score"] == (60 + 50) / 2


@needs_mongo
def test_other_goal_record_cannot_be_reanswered(guide):
    app, client, _, _ = guide
    post = make_post(client, "TCP", TWO)
    check_id = _db(app)["study_checks"].insert_one(_record(post, "시험 질문", "partial", "exam")).inserted_id
    assert retry(client, post["id"], str(check_id)).status_code == 404


@needs_mongo
def test_prompts_carry_no_learning_purpose_and_goal_setting_api_is_gone(guide):
    app, client, chat, search = guide
    post = make_post(client, "TCP", TWO)
    quiz = client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": 0}).get_json()
    client.post("/api/study/checks", json=answer_payload(quiz))
    for kind in ("quiz", "judge"):
        for _, instruction, prompt in chat.of(kind):
            assert "학습 목적" not in instruction + prompt and "기술 면접" not in prompt, kind
    assert client.put("/api/study/profile", json={"goal": "exam"}).status_code in (404, 405)
    assert "goal" not in (_db(app)["study_profile"].find_one({"_id": "default"}) or {})


@needs_mongo
def test_status_rows_carry_saved_tags_and_untagged_notes_stay(guide):
    _, client, _, _ = guide
    tagged = client.post("/api/posts", json={"title": "TCP", "body": TWO, "tags": ["네트워크", "전송"]}).get_json()
    plain = make_post(client, "태그 없음", TWO)
    rows = {r["id"]: r for r in client.get("/api/study/status").get_json()["notes"]}
    assert rows[tagged["id"]]["tags"] == ["네트워크", "전송"]
    assert rows[plain["id"]]["tags"] == []


@needs_mongo
def test_interest_registration_profile_and_direction_api_are_gone_and_write_nothing(guide):
    app, client, chat, _ = guide
    make_post(client, "TCP", TWO)
    put = client.put("/api/study/interests", json={"interests": [{"name": "네트워크", "keywords": []}]})
    assert put.status_code in (404, 405)
    assert client.get("/api/study/profile").status_code in (404, 405)
    assert client.get("/api/study/direction").status_code in (404, 405)
    assert _db(app)["study_profile"].count_documents({}) == 0
    assert chat.of("direction") == []
    assert "term_vectors" not in app.extensions  # 관심사 유사 매칭용 embedding 캐시도 열지 않는다
