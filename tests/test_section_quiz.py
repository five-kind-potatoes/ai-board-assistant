"""개념 상세 시안 개편(2026-12-15): 구간 상세창의 '이 구간 새 퀴즈'용 POST /api/study/quiz의 선택 필드 section_index.
section_index가 없으면 기존(회전식 최대 3문항) 그대로다. 가짜 LLM·임시 MongoDB DB만 쓴다."""
from board.study import quiz_sections
from tests.test_study import guide, make_post, needs_mongo  # noqa: F401 (guide는 fixture)

BODY = "# 연결\n\nSYN 다음 SYN-ACK.\n\n# 흐름\n\n윈도 크기로 조절한다.\n\n# 종료\n\nFIN을 주고받는다."


@needs_mongo
def test_section_quiz_asks_only_that_section_and_its_token_records_that_section(guide):  # noqa: F811
    app, client, chat, _ = guide
    post = make_post(client, "TCP", BODY)
    client.put("/api/study/profile", json={"goal": "interview"})
    res = client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": 1})
    assert res.status_code == 200
    quiz = res.get_json()
    [q] = quiz["questions"]
    assert q["section"] == {"index": 1, "total": 3, "title": "흐름"}
    assert quiz["question"] == q["question"] and quiz["quiz_token"] == q["quiz_token"]
    [(_, _, prompt)] = chat.of("quiz")
    sections = quiz_sections(BODY)
    assert "윈도 크기" in prompt and "SYN" not in prompt and "FIN" not in prompt  # 그 구간 원문만
    res = client.post("/api/study/checks", json={"post_id": post["id"], "question": q["question"], "answer": "윈도",
                                                 "quiz_token": q["quiz_token"], "section_index": 1})
    assert res.status_code == 201
    [check] = app.extensions["study_store"].recent_checks("interview", post["id"], limit=0)
    assert check["section_index"] == 1 and check["section_title"] == "흐름" and len(sections) == 3


@needs_mongo
def test_section_quiz_does_not_advance_the_rotating_session(guide):  # noqa: F811
    _, client, _, _ = guide
    post = make_post(client, "TCP", BODY)
    client.put("/api/study/profile", json={"goal": "interview"})
    assert client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": 2}).status_code == 200
    plain = client.post("/api/study/quiz", json={"post_id": post["id"]}).get_json()
    assert [q["section"]["index"] for q in plain["questions"]] == [0, 1, 2]  # 첫 회전 세션 그대로(offset 0)


@needs_mongo
def test_section_quiz_rejects_bad_index_without_llm_call(guide):  # noqa: F811
    _, client, chat, _ = guide
    post = make_post(client, "TCP", BODY)
    client.put("/api/study/profile", json={"goal": "interview"})
    for bad in ("1", -1, True, 1.0, None):
        res = client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": bad})
        assert res.status_code == 400, bad
    res = client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": 3})  # 화면이 본 뒤 노트가 줄었다
    assert res.status_code == 409 and "노트가 바뀌었습니다" in res.get_json()["error"]["message"]
    assert chat.of("quiz") == []
