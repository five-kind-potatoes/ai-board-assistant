"""학습 가이드 HTTP API: 목적·상태·가이드 질문·퀴즈·답변 판단. 검증·저장·LLM 호출은 하위 모듈에 맡긴다."""
import secrets

from flask import Blueprint, abort, current_app, jsonify, request
from itsdangerous import BadSignature, URLSafeSerializer

from .posts_validation import (ValidationError, validate_check, validate_goal, validate_interests, validate_question,
                               validate_quiz_request)
from .rag_answer import RagUnavailable
from .rag_api import NOT_CONFIGURED, UNAVAILABLE
from .graph_links import MIN_SCORE, post_vectors, recommend_links
from .rendering import render_markdown
from .study import (GuideUnavailable, QUIZ_ATTEMPTS, SESSION_QUESTIONS, concept_board, exclude_known_topics, interest_analysis,
                    question_key,
                    linked_notes, similarity_texts,
                    note_version, quiz_sections, section_hash, section_titles, related_notes, study_status)

bp = Blueprint("study", __name__, url_prefix="/api/study")


def _validated(validate):
    try:
        return validate(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))


GUIDE_UNAVAILABLE = "AI 퀴즈·판단을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요."
NO_GOAL = "학습 목적을 먼저 골라 주세요."
QUIZ_MISMATCH = "이 퀴즈는 지금 노트·학습 목적과 맞지 않습니다. 퀴즈를 다시 받아 주세요."
NOTE_CHANGED = "노트가 바뀌었습니다. 퀴즈를 다시 받아 주세요."
GOAL_CHANGED = "학습 목적이 바뀌었습니다. 퀴즈를 다시 받아 주세요."
RETRY_LEGACY = "노트 버전 정보가 없는 이전 기록이라 같은 질문에 다시 답할 수 없습니다. 새 퀴즈를 받아 주세요."
RETRY_CHANGED = "이 기록 이후 노트가 바뀌어 같은 질문에 다시 답할 수 없습니다. 새 퀴즈를 받아 주세요."
QUIZ_EXHAUSTED = ("이 노트에서 이전과 다른 새 질문을 만들지 못했습니다. 잠시 후 다시 시도하거나, "
                  "이미 답한 질문은 확인 기록의 '이 질문에 다시 답하기'로 풀 수 있습니다.")


def _quiz_signer():
    # 퀴즈 질문·노트·목적을 서버 서명으로 묶어, 다른 노트·목적의 상태를 바꾸는 답변 제출을 막는다.
    # shortcut: 키가 프로세스마다 새로 생겨 서버를 다시 켜면 열린 퀴즈는 다시 받아야 한다, 여러 프로세스로 띄우면 공유 키로 바꾼다.
    key = current_app.extensions.setdefault("study_quiz_key", secrets.token_bytes(32))
    return URLSafeSerializer(key, salt="study-quiz")


def _guide():
    guide = current_app.extensions.get("study_guide")
    if guide is None:
        abort(503, description=NOT_CONFIGURED)
    return guide


def _goal_and_post(post_id):
    goal = _study().get_goal()
    if goal is None:
        abort(400, description=NO_GOAL)
    post = _post(post_id)
    return goal, post


def _post(post_id):
    post = current_app.extensions["post_store"].get(post_id)
    if post is None:
        abort(404, description="게시글을 찾을 수 없습니다.")
    assert post is not None  # abort가 반환하지 않음을 정적 검사에도 알린다.
    return post


def _study():
    return current_app.extensions["study_store"]


@bp.get("/profile")
def get_profile():
    return jsonify(goal=_study().get_goal(), interests=_study().get_interests())


@bp.put("/profile")
def put_profile():
    return jsonify(goal=_study().set_goal(_validated(validate_goal)))


@bp.put("/interests")
def put_interests():
    return jsonify(interests=_study().set_interests(_validated(validate_interests)))


def _status():
    goal, _, notes = _status_and_posts()
    return goal, notes


def _status_and_posts():
    goal = _study().get_goal()
    checks = _study().list_checks(goal) if goal else []
    posts = current_app.extensions["post_store"].list_for_study()
    return goal, posts, study_status(posts, checks, goal)


def _content_links(post_ids, concept_id):
    """홈 그래프와 같은 내용 유사도 연결. RAG 꺼짐·벡터 없음·읽기 실패면 None(같은 태그만 쓴다)."""
    rag = current_app.extensions.get("rag_sync")
    if rag is None:
        return None
    try:
        vectors = post_vectors(rag.index.body_vectors())
    except Exception:
        current_app.logger.exception("개념 상세 연결 계산 실패")
        return None
    return recommend_links(post_ids, vectors) if concept_id in vectors else None


@bp.get("/concepts/<post_id>")
def concept(post_id):
    """개념 상세(노트 하나 = 개념 하나): 상태, 현재 목적의 최근 기록, 결정적 관련 노트. LLM을 부르지 않는다."""
    # 표시할 행·태그·지문을 모두 한 번 읽은 목록에서 만든다(따로 읽으면 사이에 바뀐 노트가 섞인다).
    goal, posts, notes = _status_and_posts()
    post = next((p for p in posts if p["id"] == post_id), None)
    row = next((n for n in notes if n["id"] == post_id), None)
    if post is None or row is None:
        abort(404, description="게시글을 찾을 수 없습니다.")
    assert post is not None and row is not None
    tags = {p["id"]: p["tags"] for p in posts}
    version = note_version(post["title"], post["body"])
    links = _content_links([p["id"] for p in posts], post["id"])
    # shortcut: 한 사람용이라 그 노트의 현재 목적 기록을 모두 읽는다, 기록이 수천 개로 늘면 질문·구간별 집계 쿼리로 바꾼다.
    checks = _study().recent_checks(goal, post["id"], limit=0) if goal else []
    sections = quiz_sections(post["body"])
    board = concept_board(checks, sections, version, section_titles(sections, post.get("section_meta")))
    return jsonify(goal=goal, concept={**row, "tags": tags[post["id"]]},
                   checks=board["questions"][:5],  # 질문별 최신 1건의 최근 5개
                   **board,
                   related=related_notes(post["id"], notes, tags, links), neighbors=linked_notes(post["id"], notes, links),
                   links_available=links is not None, link_min_score=MIN_SCORE)


@bp.get("/status")
def status():
    goal, notes = _status()
    return jsonify(goal=goal, notes=notes)


@bp.post("/concepts/<post_id>/related-topics")
def related_topics(post_id):
    """AI 일반 개념 추천(버튼 요청). 입력은 목적·제목·태그·기존 노트 제목뿐. 실패·형식 오류는 503, 저장하지 않는다.
    이미 노트로 정리된 개념을 거른 뒤 모두 빠지면 200 빈 목록이다."""
    guide = _guide()
    post = _post(post_id)
    titles = [p["title"] for p in current_app.extensions["post_store"].list_for_study()]
    try:
        items = guide.related_topics(_study().get_goal(), post["title"], post["tags"], titles)
    except GuideUnavailable as e:
        current_app.logger.warning("관련 주제 추천 실패: %s", e)
        abort(503, description="AI 추천을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요.")
    return jsonify(items=exclude_known_topics(items, [post["title"], *titles]))


@bp.get("/direction")
def direction():
    """관심사 기준 전체 방향: 결정적 분석(직접 일치 → embedding 유사 일치)과 AI 새 주제(노트 밖)를 나눠 돌려준다.
    관심사가 없으면 embedding·LLM을 부르지 않는다. embedding이 꺼졌거나 실패하면 직접 일치만으로 200 similar_error,
    AI가 꺼졌거나 실패해도 결정적 분석은 그대로 준다(200 topics_error)."""
    goal, posts, notes = _status_and_posts()
    interests = _study().get_interests()
    tags = {p["id"]: p["tags"] for p in posts}
    vectors, similar_error = None, None
    if interests:
        terms = current_app.extensions.get("term_vectors")
        if terms is None:
            similar_error = "유사 매칭(embedding)이 꺼져 있어 태그·제목 직접 일치만 보입니다."
        else:
            try:
                vectors = terms.vectors(similarity_texts(interests, notes, tags))
            except Exception:
                current_app.logger.exception("관심사 유사 매칭 embedding 실패")  # 노트 제목·태그는 로그에 남기지 않는다
                similar_error = "유사 매칭을 지금 할 수 없어 태그·제목 직접 일치만 보입니다."
    result = {"goal": goal, **interest_analysis(interests, notes, tags, vectors, current_app.config["INTEREST_SIMILAR_MIN"]),
              "new_topics": []}
    if similar_error:
        result["similar_error"] = similar_error
    if not interests:
        return jsonify(result)
    guide = current_app.extensions.get("study_guide")
    if guide is None:
        result["topics_error"] = "AI 도우미가 꺼져 있어 새 주제 제안이 없습니다. 위 관심사별 분석은 그대로입니다."
        return jsonify(result)
    try:
        result["new_topics"] = guide.new_topics(goal, result)
    except GuideUnavailable as e:
        current_app.logger.warning("새 주제 제안 실패: %s", e)
        result["topics_error"] = "AI 새 주제 제안을 지금 만들 수 없습니다. 위 관심사별 분석은 그대로입니다."
    return jsonify(result)


@bp.post("/ask")
def ask():
    """과제 RAG 질문: 기존 근거 답변(RagAnswerer.ask)에 참고 글 학습 상태와 별도 AI 제안 기준을 붙인다."""
    question = _validated(validate_question)
    answerer, guide = current_app.extensions.get("rag_answerer"), current_app.extensions.get("study_guide")
    if answerer is None or guide is None:
        abort(503, description=NOT_CONFIGURED)
    try:
        result = answerer.ask(question)
    except RagUnavailable:
        current_app.logger.exception("학습 가이드 RAG 답변 실패")
        abort(503, description=UNAVAILABLE)
    goal, notes = _status()
    status = {n["id"]: n["status"] for n in notes}
    result["sources"] = [{**s, "status": status.get(s["id"])} for s in result["sources"]]
    try:
        result.update(guide.suggest(question, goal, [s["title"] for s in result["sources"]]))
    except GuideUnavailable as e:
        # 제안 장애가 이미 만든 근거 답변을 가리지 않게 한다. 질문·노트 내용은 로그에 남기지 않는다.
        current_app.logger.warning("AI 제안 실패: %s", e)
        result["suggestion_error"] = "AI 제안 기준을 만들지 못했습니다."
    return jsonify(result)


@bp.post("/quiz")
def quiz():
    post_id, wanted = _validated(validate_quiz_request)
    goal, post = _goal_and_post(post_id)
    sections = quiz_sections(post["body"])
    titles = section_titles(sections, post.get("section_meta"))
    version = note_version(post["title"], post["body"])
    if wanted is not None:
        # 개념 상세 구간 상세창의 '이 구간 새 퀴즈': 그 구간 한 문항. 회전 세션의 시작점은 건드리지 않는다.
        if wanted >= len(sections):
            abort(409, description=NOTE_CHANGED)
        indices = [wanted]
    else:
        offset = _study().next_quiz_offset(post["id"], goal, version) % len(sections)
        count = min(SESSION_QUESTIONS, len(sections))
        # 균등 간격으로 이번 세션을 뽑고, 재수행마다 시작점을 돌린다.
        indices = list(dict.fromkeys((offset + k * len(sections) // count) % len(sections) for k in range(count)))
    # 이 노트에서 이미 낸 질문(발급·답변, 목적·버전 무관)과 정규화 일치하면 다시 만들고, 상한까지 못 만들면 그 구간은 뺀다.
    # 반환 계약: 성공한 문항만(1개 이상), question·quiz_token은 첫 문항. 하나도 없으면 409. LLM 실패는 전체 503이며 이번 예약을 푼다.
    store = _study()
    asked = store.asked_questions(post["id"])
    keys = {question_key(q) for q in asked}
    questions, reserved = [], []
    try:
        for index in indices:
            section = sections[index]
            meta = {"goal": goal, "note_version": version, "section_index": index}
            for _ in range(QUIZ_ATTEMPTS):
                question = _guide().quiz(goal, post["title"], section, asked)
                key = question_key(question)
                reservation = None if key in keys else store.reserve_question(post["id"], question, meta)
                keys.add(key)
                if question not in asked:
                    asked.insert(0, question)
                if reservation is not None:
                    reserved.append(reservation)
                    break
            else:
                continue
            token = _quiz_signer().dumps({"post_id": post["id"], "goal": goal, "question": question,
                                          "note_version": version, "section_index": index,
                                          "section_hash": section_hash(section)})
            # 질문의 수식은 본문과 같은 서버 변환(HTML escape + dollarmath)으로 표시한다. 제출·서명은 원문 question.
            questions.append({"question": question, "question_html": render_markdown(question), "quiz_token": token,
                              "section": {"index": index, "total": len(sections), "title": titles[index]}})
    except GuideUnavailable as e:
        store.release_questions(reserved)
        current_app.logger.warning("퀴즈 생성 실패: %s", e)
        abort(503, description=GUIDE_UNAVAILABLE)
    if not questions:
        abort(409, description=QUIZ_EXHAUSTED)
    return jsonify(post={"id": post["id"], "title": post["title"]}, questions=questions,
                   question=questions[0]["question"], question_html=questions[0]["question_html"],
                   quiz_token=questions[0]["quiz_token"])


@bp.post("/concepts/<post_id>/checks/<check_id>/retry")
def retry_check(post_id, check_id):
    """기록의 같은 질문에 다시 답할 새 확인값. 기록 당시와 같은 노트 버전일 때만 발급하고, 제출은 기존 /checks가 맡는다.
    LLM을 부르지 않으며 기록하지 않는다."""
    goal, post = _goal_and_post(post_id)
    record = _study().get_check(check_id, goal, post["id"])
    if record is None:
        abort(404, description="확인 기록을 찾을 수 없습니다.")
    assert record is not None
    version = note_version(post["title"], post["body"])
    if not record.get("note_version"):
        abort(409, description=RETRY_LEGACY)
    if record["note_version"] != version:
        abort(409, description=RETRY_CHANGED)
    claims = {"post_id": post["id"], "goal": goal, "question": record["question"], "note_version": version}
    result = {"post": {"id": post["id"], "title": post["title"]}, "question": record["question"],
              "question_html": render_markdown(record["question"])}
    if "section_index" in record:
        sections = quiz_sections(post["body"])
        index = record["section_index"]
        if type(index) is not int or not 0 <= index < len(sections):
            abort(409, description=RETRY_CHANGED)  # 같은 버전이면 생기지 않지만 깨진 기록을 판단에 쓰지 않는다
        claims.update(section_index=index, section_hash=section_hash(sections[index]))
        result["section"] = {"index": index, "total": len(sections),
                             "title": section_titles(sections, post.get("section_meta"))[index]}
    return jsonify(**result, quiz_token=_quiz_signer().dumps(claims))


@bp.post("/checks")
def add_check():
    fields = _validated(validate_check)
    goal = _study().get_goal()
    if goal is None:
        abort(400, description=NO_GOAL)
    try:
        issued = _quiz_signer().loads(fields["quiz_token"])
    except BadSignature:
        abort(400, description=QUIZ_MISMATCH)
    expected = {"post_id": fields["post_id"], "goal": goal, "question": fields["question"],
                "note_version": issued.get("note_version") if isinstance(issued, dict) else None}
    if isinstance(issued, dict) and "section_index" in issued:
        expected.update(section_index=issued.get("section_index"), section_hash=issued.get("section_hash"))
    if (not isinstance(issued, dict) or not isinstance(expected["note_version"], str)
            or issued != expected or ("section_index" in issued and
                (type(issued["section_index"]) is not int or
                 fields["section_index"] != issued["section_index"]
                 or not isinstance(issued["section_hash"], str)))):
        abort(400, description=QUIZ_MISMATCH)
    post = _post(fields["post_id"])
    if note_version(post["title"], post["body"]) != issued["note_version"]:
        abort(409, description=NOTE_CHANGED)
    section = post["body"]
    section_evidence = {}
    if "section_index" in issued:
        sections = quiz_sections(post["body"])
        index = issued["section_index"]
        if index >= len(sections) or section_hash(sections[index]) != issued["section_hash"]:
            abort(409, description=NOTE_CHANGED)
        section = sections[index]
        section_evidence = {"section_index": index, "section_total": len(sections),
                            "section_title": section_titles(sections, post.get("section_meta"))[index]}
    try:
        judged = _guide().judge(goal, post["title"], section, fields["question"], fields["answer"])
    except GuideUnavailable as e:
        current_app.logger.warning("답변 판단 실패: %s", e)  # 답·노트 내용은 남기지 않는다
        abort(503, description=GUIDE_UNAVAILABLE)
    current_post = _post(post["id"])
    if note_version(current_post["title"], current_post["body"]) != issued["note_version"]:
        abort(409, description=NOTE_CHANGED)
    if _study().get_goal() != goal:
        abort(409, description=GOAL_CHANGED)
    created_at = _study().save_check({"post_id": post["id"], "goal": goal, "question": fields["question"],
                                     "answer": fields["answer"], "verdict": judged["verdict"],
                                     "feedback": judged["feedback"], "note_version": issued["note_version"],
                                     **section_evidence})
    return jsonify(post={"id": post["id"], "title": post["title"]}, created_at=created_at, **judged), 201
