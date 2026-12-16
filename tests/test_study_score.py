"""학습 점수(2026-12-15 사용자 확정): 구간 50점 시작, 고유 질문마다 +10, 현재 판단 partial −15·not_yet −30(2026-12-16 변경, 이전 −10·−20),
구간 0..100으로 자른 뒤 노트 = 모든 구간 평균(미확인 구간 50). 현재 노트 버전·현재 목적의 구간 기록만, 질문별 최신 1건만 센다.
순수 함수는 DB 없이, 저장·API는 임시 MongoDB DB와 가짜 LLM으로 확인한다."""
import json

from bson import ObjectId

from board.study import concept_board, related_notes, study_status, note_version, quiz_sections
from tests.test_study import answer_payload, guide, make_post, needs_mongo, retry  # noqa: F401 (guide는 fixture)

TWO = "# 앞\n가\n\n# 뒤\n나\n"


def rec(n, question, verdict, section=0, version="v1", goal="interview", post="p"):
    """최신순 입력용 기록. n이 클수록 최근."""
    doc = {"_id": f"c{n}", "post_id": post, "goal": goal, "question": question, "answer": f"답 {n}", "verdict": verdict,
           "feedback": "f", "created_at": f"2026-12-{n:02d}T00:00:00.000Z", "note_version": version,
           "section_index": section, "section_total": 2, "section_title": "t"}
    if version is None:
        del doc["note_version"]
    if section is None:
        for k in ("section_index", "section_total", "section_title"):
            del doc[k]
    return doc


SECTIONS = ["# 앞\n가\n", "# 뒤\n나\n"]


# --- 2026-12-16 사용자 정정: 질문 하나의 최종 순증감 = 이해함 +10, 부분 이해 −15, 아직 아님 −30 ---

def test_each_question_net_change_is_plus10_minus15_minus30():
    for verdict, expected in (("understood", 60), ("partial", 35), ("not_yet", 20)):
        board = concept_board([rec(1, "a?", verdict)], SECTIONS, "v1")
        assert [s["score"] for s in board["sections"]] == [expected, 50], verdict
    # 앞 구간 50 + 10 − 15 − 30 = 15, 노트 = (15 + 50) / 2
    board = concept_board([rec(3, "c?", "not_yet"), rec(2, "b?", "partial"), rec(1, "a?", "understood")], SECTIONS, "v1")
    assert [s["score"] for s in board["sections"]] == [15, 50] and board["score"]["value"] == 32.5


def test_section_level_is_incomplete_without_records_else_by_score_30_50():
    from board.study import section_level
    assert section_level(50, 0) == "incomplete"  # 기록 없음: 점수 50이어도 미완료
    assert [section_level(s, 1) for s in (0, 30, 31, 50, 51, 100)] == [
        "not_yet", "not_yet", "partial", "partial", "understood", "understood"]


def test_board_section_level_follows_score_and_keeps_question_verdicts_on_cards():
    def first(checks):
        return concept_board(checks, SECTIONS, "v1")["sections"][0]
    # 30: 이해함 + 아직 아님(50 + 10 − 30) → 아직 아님. 최신 질문 판단(이해함)과 다르다.
    s = first([rec(2, "b?", "understood"), rec(1, "a?", "not_yet")])
    assert (s["score"], s["level"], s["answered"]) == (30, "not_yet", 2) and "verdict" not in s
    # 50: 이해함 3 + 아직 아님 1 → 부분 완료
    s = first([rec(4, "d?", "understood"), rec(3, "c?", "understood"), rec(2, "b?", "understood"), rec(1, "a?", "not_yet")])
    assert (s["score"], s["level"]) == (50, "partial")
    # 55: 이해함 2 + 부분 이해 1 → 이해 완료(최신 질문은 부분 이해)
    board = concept_board([rec(3, "c?", "partial"), rec(2, "b?", "understood"), rec(1, "a?", "understood")], SECTIONS, "v1")
    assert (board["sections"][0]["score"], board["sections"][0]["level"]) == (55, "understood")
    assert [q["verdict"] for q in board["questions"]] == ["partial", "understood", "understood"]  # 카드 판단은 그대로
    assert (board["sections"][1]["level"], board["sections"][1]["answered"]) == ("incomplete", 0)
    assert board["score"]["checked"] == 1
    # 다른 버전·구간 없는 기록만 있는 구간은 미완료(점수에도 상태에도 들지 않는다)
    s = first([rec(2, "옛?", "understood", version="old"), rec(1, "구간 없음?", "not_yet", section=None)])
    assert (s["score"], s["level"], s["answered"]) == (50, "incomplete", 0)


def test_note_score_is_average_of_sections_including_unanswered_50():
    board = concept_board([rec(2, "b?", "understood"), rec(1, "a?", "understood")], SECTIONS, "v1")
    assert [s["score"] for s in board["sections"]] == [70, 50]
    assert board["score"] == {"value": 60, "checked": 1, "total": 2}  # 노트 = 구간 평균(미확인 50 포함)


def test_reanswer_of_same_question_replaces_deduction_without_second_bonus():
    # 같은 (버전, 구간, 질문)의 과거 중복 기록은 최신 1건만 센다: not_yet → understood로 회복, +10은 한 번
    board = concept_board([rec(3, "a?", "understood"), rec(2, "a?", "not_yet"), rec(1, "a?", "partial")], SECTIONS, "v1")
    assert board["sections"][0]["score"] == 60 and board["sections"][0]["level"] == "understood"
    assert board["sections"][0]["answered"] == 1
    [card] = board["questions"]
    assert card["id"] == "c3" and "attempts" not in card  # 화면도 질문별 최신 1건만


def test_scores_are_clamped_per_section_after_summing_in_any_order():
    many_wrong = [rec(n, f"q{n}?", "not_yet") for n in range(9, 0, -1)]  # 50 − 9×30 = −220 → 0
    assert concept_board(many_wrong, SECTIONS, "v1")["sections"][0]["score"] == 0
    many_right = [rec(n, f"q{n}?", "understood") for n in range(9, 0, -1)]  # 50 + 90 = 140 → 100
    assert concept_board(many_right, SECTIONS, "v1")["sections"][0]["score"] == 100
    # 마지막에 한 번만 자른다: 순서와 무관(먼저 −가 쌓여도 0에서 멈췄다 다시 오르지 않는다)
    # 50 − 3×30 + 6×10 = 20 (단계마다 자르면 0에서 다시 올라 60이 된다)
    mixed = [rec(n, f"w{n}?", "not_yet") for n in range(3, 0, -1)] + [rec(n, f"r{n}?", "understood") for n in range(9, 3, -1)]
    assert concept_board(sorted(mixed, key=lambda c: c["created_at"], reverse=True), SECTIONS, "v1")["sections"][0]["score"] == 20


def test_other_version_legacy_and_out_of_range_records_do_not_score():
    checks = [rec(5, "옛?", "understood", version="old"), rec(4, "지문 없음?", "not_yet", version=None),
              rec(3, "구간 없음?", "not_yet", section=None), rec(2, "범위 밖?", "not_yet", section=7)]
    board = concept_board(checks, SECTIONS, "v1")
    assert [s["score"] for s in board["sections"]] == [50, 50] and board["score"]["value"] == 50
    assert {q["question"] for q in board["questions"]} == {"옛?", "지문 없음?", "구간 없음?", "범위 밖?"}  # 기록은 그대로 보인다


def note(pid, body=TWO, created="2026-12-01T00:00:00.000Z", title=None):
    return {"id": pid, "title": title or pid, "body": body, "created_at": created, "updated_at": None}


def scored(pid, question, verdict, n, section=0, body=TWO, goal="interview", version=None):
    c = rec(n, question, verdict, section=section, goal=goal, post=pid,
            version=version or note_version(pid, body))
    return {k: c[k] for k in ("post_id", "goal", "question", "verdict", "created_at", "note_version", "section_index")}


def test_status_carries_note_score_and_orders_low_score_first_then_status_newest_id():
    notes = [note("ok", created="2026-12-05T00:00:00.000Z"), note("bad"), note("fresh", created="2026-12-04T00:00:00.000Z"),
             note("half", created="2026-12-03T00:00:00.000Z"), note("old", created="2026-12-02T00:00:00.000Z")]
    checks = [scored("bad", "x?", "not_yet", 1), scored("ok", "y?", "understood", 2), scored("half", "z?", "partial", 3),
              scored("old", "w?", "partial", 4, version="stale")]  # 버전이 다른 기록: 상태는 review, 점수는 50
    rows = study_status(notes, list(reversed(checks)), "interview")
    assert [(r["id"], r["score"], r["status"]) for r in rows] == [
        ("bad", 35, "review"), ("half", 42.5, "review"), ("old", 50, "review"), ("fresh", 50, "unchecked"), ("ok", 55, "checked")]
    # 목적이 다르거나 없으면 기록이 점수에 들지 않는다
    assert all(r["score"] == 50 for r in study_status(notes, checks, "exam"))
    assert all(r["score"] == 50 for r in study_status(notes, checks, None))


def test_status_counts_only_latest_of_duplicate_question_records():
    checks = [scored("p", "a?", "not_yet", 1), scored("p", "a?", "understood", 2), scored("p", "b?", "partial", 3, section=1)]
    [row] = study_status([note("p")], checks, "interview")
    assert row["score"] == 47.5  # 앞 60(최신 understood, +10 한 번), 뒤 35(partial 50−15) → 평균 47.5


def test_related_notes_follow_score_priority_before_evidence():
    rows = [{"id": i, "title": i, "status": s, "updated_after_check": False, "quiz_available": True, "score": v}
            for i, s, v in [("low", "checked", 30), ("me", "review", 50), ("mid", "review", 50), ("hi", "review", 80)]]
    tags = {"me": ["T"], "low": ["T"], "mid": ["T"], "hi": ["T"]}
    links = [{"source": "hi", "target": "me", "score": 0.9}]
    assert [r["id"] for r in related_notes("me", rows, tags, links)] == ["low", "mid", "hi"]


# --- 같은 질문 재응답: 저장된 최신 기록을 고친다(새 기록·+10 중복 없음), 과거 중복 기록은 보존 ---

def raw_checks(app):
    return app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["study_checks"]


def judged(verdict, feedback="피드백"):
    return json.dumps({"verdict": verdict, "feedback": feedback}, ensure_ascii=False)


def first_answer(app, client, chat, verdict="not_yet"):
    post = make_post(client, "TCP", TWO)
    q = client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": 0}).get_json()
    chat.replies["judge"] = judged(verdict, "처음 피드백")
    assert client.post("/api/study/checks", json=answer_payload(q, answer="처음 답")).status_code == 201
    [doc] = raw_checks(app).find()
    return post, q, doc


@needs_mongo
def test_reanswer_updates_latest_record_in_place_and_recovers_score_without_second_bonus(guide):  # noqa: F811
    app, client, chat, _ = guide
    post, q, doc = first_answer(app, client, chat)
    concept = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert [s["score"] for s in concept["sections"]] == [20, 50] and concept["concept"]["score"] == 35
    issued = retry(client, post["id"], str(doc["_id"])).get_json()
    chat.replies["judge"] = judged("understood", "다시 본 피드백")
    for answer in ("고친 답", "한 번 더 고친 답"):  # 같은 확인값으로 다시 내도(재제출) 기록은 하나
        assert client.post("/api/study/checks", json=answer_payload(issued, answer=answer)).status_code == 201
    [after] = raw_checks(app).find()
    assert after["_id"] == doc["_id"]
    assert (after["answer"], after["verdict"], after["feedback"]) == ("한 번 더 고친 답", "understood", "다시 본 피드백")
    assert after["created_at"] > doc["created_at"]  # 최신 시각으로 갱신
    assert {k: after[k] for k in ("question", "goal", "note_version", "section_index")} == \
        {k: doc[k] for k in ("question", "goal", "note_version", "section_index")}
    concept = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert [s["score"] for s in concept["sections"]] == [60, 50] and concept["concept"]["score"] == 55
    [card] = concept["questions"]
    assert card["answer"] == "한 번 더 고친 답" and card["id"] == str(doc["_id"])
    status = client.get("/api/study/status").get_json()["notes"]
    assert [(n["id"], n["score"], n["status"]) for n in status] == [(post["id"], 55, "checked")]


@needs_mongo
def test_reanswer_keeps_older_duplicate_records_and_other_goal_records_untouched(guide):  # noqa: F811
    app, client, chat, _ = guide
    post, q, doc = first_answer(app, client, chat)
    older = {**{k: v for k, v in doc.items() if k != "_id"}, "_id": ObjectId(), "answer": "과거 중복",
             "created_at": doc["created_at"].replace(year=2020)}
    other_goal = {**older, "_id": ObjectId(), "goal": "exam", "answer": "다른 목적"}
    raw_checks(app).insert_many([older, other_goal])
    issued = retry(client, post["id"], str(doc["_id"])).get_json()
    chat.replies["judge"] = judged("partial")
    assert client.post("/api/study/checks", json=answer_payload(issued, answer="새 답")).status_code == 201
    docs = {d["_id"]: d for d in raw_checks(app).find()}
    assert len(docs) == 3  # 지우거나 합치지 않는다
    assert docs[doc["_id"]]["answer"] == "새 답"  # 최신 1건만 고친다
    assert docs[older["_id"]] == older and docs[other_goal["_id"]] == other_goal
    concept = client.get(f"/api/study/concepts/{post['id']}").get_json()
    assert [c["answer"] for c in concept["questions"]] == ["새 답"] and concept["sections"][0]["score"] == 35


@needs_mongo
def test_failed_or_conflicting_reanswer_keeps_the_stored_answer(guide):  # noqa: F811
    app, client, chat, _ = guide
    post, q, doc = first_answer(app, client, chat)
    issued = retry(client, post["id"], str(doc["_id"])).get_json()
    chat.replies["judge"] = RuntimeError("판단 실패")
    assert client.post("/api/study/checks", json=answer_payload(issued, answer="실패 답")).status_code == 503
    bad = answer_payload(issued, answer="위조", question="다른 질문")
    chat.replies["judge"] = judged("understood")
    assert client.post("/api/study/checks", json=bad).status_code == 400
    client.put(f"/api/posts/{post['id']}", json={"title": "TCP", "body": TWO + "추가\n", "tags": []})
    assert client.post("/api/study/checks", json=answer_payload(issued, answer="바뀐 노트")).status_code == 409
    assert list(raw_checks(app).find()) == [doc]


# --- 새 퀴즈: 노트 단위로 과거 발급(미응답 포함)·답변 질문과 정규화 정확 일치하는 질문을 다시 내지 않는다 ---

def section_quiz(client, post, index=0):
    return client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": index})


def issued_docs(app):
    return list(app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["study_quiz_questions"].find())


@needs_mongo
def test_unanswered_issued_question_is_not_issued_again_and_exhaustion_is_explicit_409(guide):  # noqa: F811
    app, client, chat, _ = guide
    post = make_post(client, "TCP", TWO)
    chat.replies["quiz"] = "SYN 다음에 오는 단계는?"
    first = section_quiz(client, post)
    assert first.status_code == 200 and first.get_json()["question"] == "SYN 다음에 오는 단계는?"
    assert [(d["post_id"], d["question"]) for d in issued_docs(app)] == [(post["id"], "SYN 다음에 오는 단계는?")]
    chat.calls.clear()
    chat.replies["quiz"] = ["syn  다음에 오는 단계는!", "SYN 다음에 오는 단계는?"]  # 공백·대소문자·구두점만 다르면 같은 질문
    again = section_quiz(client, post)
    assert again.status_code == 409 and "새 질문" in again.get_json()["error"]["message"]
    quiz_calls = chat.of("quiz")
    assert len(quiz_calls) == 3  # 처음 + 유한 재생성 2번
    assert all("SYN 다음에 오는 단계는?" in prompt for _, _, prompt in quiz_calls)  # 피할 질문을 알려 준다
    assert len(issued_docs(app)) == 1
    # 다른 노트는 같은 질문을 낼 수 있다(범위는 노트 단위)
    other = make_post(client, "UDP", TWO)
    chat.replies["quiz"] = "SYN 다음에 오는 단계는?"
    assert section_quiz(client, other).status_code == 200


@needs_mongo
def test_regenerates_until_unique_and_blocks_previously_answered_questions_of_any_goal_including_legacy(guide):  # noqa: F811
    app, client, chat, _ = guide
    post = make_post(client, "TCP", TWO)
    # 발급 기록 없이 예전에 저장된 답변 기록(다른 목적, 구간·버전 정보 없음)도 '이전 퀴즈 내역'이다
    app.extensions["study_store"].add_check({"post_id": post["id"], "goal": "exam", "question": "예전 질문?",
                                             "answer": "a", "verdict": "partial", "feedback": "f"})
    chat.replies["quiz"] = ["예전 질문", "새 질문?"]
    res = section_quiz(client, post)
    assert res.status_code == 200 and res.get_json()["question"] == "새 질문?"
    assert len(chat.of("quiz")) == 2 and "예전 질문?" in chat.of("quiz")[0][2]


@needs_mongo
def test_session_returns_only_unique_questions_and_fails_explicitly_when_none(guide):  # noqa: F811
    app, client, chat, _ = guide
    three = "# 가\n가 내용\n\n# 나\n나 내용\n\n# 다\n다 내용\n"
    post = make_post(client, "세 구간", three)
    chat.replies["quiz"] = ["첫 질문?", "첫 질문?", "첫 질문?", "첫 질문?", "둘째 질문?", "첫 질문?"]
    res = client.post("/api/study/quiz", json={"post_id": post["id"]})
    assert res.status_code == 200
    body = res.get_json()
    # 1번 구간: 첫 질문. 2번 구간: 중복 3번 → 건너뜀. 3번 구간: 둘째 질문. 반환은 성공한 문항만, question은 첫 문항
    assert [q["question"] for q in body["questions"]] == ["첫 질문?", "둘째 질문?"]
    assert body["question"] == "첫 질문?" and body["quiz_token"] == body["questions"][0]["quiz_token"]
    assert len({q["section"]["index"] for q in body["questions"]}) == 2
    chat.replies["quiz"] = ["첫 질문?", "둘째 질문?"]
    res = client.post("/api/study/quiz", json={"post_id": post["id"]})
    assert res.status_code == 409 and len(issued_docs(app)) == 2  # 하나도 못 만들면 명시적 실패, 새 발급 없음


@needs_mongo
def test_llm_failure_mid_session_is_503_and_releases_this_requests_reservations(guide):  # noqa: F811
    app, client, chat, _ = guide
    post = make_post(client, "두 구간", TWO)
    chat.replies["quiz"] = ["보여 주지 못한 질문?", RuntimeError("생성 실패")]
    assert client.post("/api/study/quiz", json={"post_id": post["id"]}).status_code == 503
    assert issued_docs(app) == []  # 사용자에게 보이지 않은 질문은 예약을 풀어 이후에 낼 수 있다
    chat.replies["quiz"] = "보여 주지 못한 질문?"
    assert section_quiz(client, post).status_code == 200


@needs_mongo
def test_reservation_is_atomic_per_note_and_normalized_question(guide):  # noqa: F811
    app, client, chat, _ = guide
    store = app.extensions["study_store"]
    meta = {"goal": "interview", "note_version": "v", "section_index": 0}
    assert store.reserve_question("p", "같은 질문?", meta) is not None
    assert store.reserve_question("p", " 같은  질문! ", meta) is None  # 고유 인덱스: 동시에 와도 하나만 성공
    assert store.reserve_question("q", "같은 질문?", meta) is not None


@needs_mongo
def test_reanswer_reissues_the_recorded_question_without_uniqueness_block(guide):  # noqa: F811
    app, client, chat, _ = guide
    post, q, doc = first_answer(app, client, chat)
    assert retry(client, post["id"], str(doc["_id"])).status_code == 200  # 같은 질문 다시 답하기는 새 퀴즈가 아니다
