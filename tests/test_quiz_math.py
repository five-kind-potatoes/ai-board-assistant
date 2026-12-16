"""AI 퀴즈 질문의 수식: 서버가 기존 render_markdown(HTML escape + dollarmath)으로 question_html을 만들고, 원문 question은 그대로 둔다."""
from tests.test_study import answer_payload, guide, make_post, needs_mongo, retry  # noqa: F401 (guide는 fixture)

QUESTION = "$x^2$의 미분은? <script>alert(1)</script>"
MATH = '<span class="math inline">x^2</span>'


@needs_mongo
def test_quiz_retry_and_concept_cards_carry_escaped_question_html_with_math(guide):  # noqa: F811
    app, client, chat, _ = guide
    post = make_post(client)
    client.put("/api/study/profile", json={"goal": "interview"})
    chat.replies["quiz"] = QUESTION
    quiz = client.post("/api/study/quiz", json={"post_id": post["id"], "section_index": 0}).get_json()
    [q] = quiz["questions"]
    assert q["question"] == QUESTION  # 제출·서명에는 원문을 쓴다
    assert MATH in q["question_html"] and "<script>" not in q["question_html"] and "&lt;script&gt;" in q["question_html"]
    assert quiz["question_html"] == q["question_html"]
    assert client.post("/api/study/checks", json=answer_payload({**q, "post": quiz["post"]})).status_code == 201

    concept = client.get(f"/api/study/concepts/{post['id']}").get_json()
    [card] = concept["questions"]
    assert card["question"] == QUESTION and MATH in card["question_html"]
    again = retry(client, post["id"], card["id"]).get_json()
    assert again["question"] == QUESTION and MATH in again["question_html"]
