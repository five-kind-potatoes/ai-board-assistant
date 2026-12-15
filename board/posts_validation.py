"""게시글·note(저장 필드 comments)·AI 도우미 질문 입력 검증. HTTP와 저장소를 모르며, 잘못된 입력은 ValidationError로 알린다."""

# 로그인 연결 전 작성자 기본값. 로그인을 붙이면 이 값 대신 세션 사용자 이름을 넣는 자리다.
DEFAULT_AUTHOR = "unknown"

LIMITS = {"title": 200, "body": 50000, "author": 50, "tag": 30, "tags": 3, "comment": 5000, "question": 1000, "answer": 5000}

POST_FIELDS = {"title", "body", "author", "tags"}
COMMENT_FIELDS = {"author", "body"}
COMMENT_UPDATE_FIELDS = {"body"}
QUESTION_FIELDS = {"question"}


class ValidationError(ValueError):
    pass


def _object(data, allowed):
    if not isinstance(data, dict):
        raise ValidationError("요청 본문은 JSON 객체여야 합니다.")
    unknown = set(data) - allowed
    if unknown:
        raise ValidationError(f"알 수 없는 필드: {', '.join(sorted(unknown))}")
    return data


def _text(data, field, limit, label):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label}은(는) 비어 있지 않은 문자열이어야 합니다.")
    if len(value) > limit:
        raise ValidationError(f"{label}은(는) {limit}자 이하여야 합니다.")
    return value


def _tags(data):
    tags = data.get("tags", [])
    if not isinstance(tags, list) or len(tags) > LIMITS["tags"]:
        raise ValidationError(f"태그는 {LIMITS['tags']}개 이하의 문자열 배열이어야 합니다.")
    result = []
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip() or len(tag.strip()) > LIMITS["tag"]:
            raise ValidationError(f"각 태그는 1~{LIMITS['tag']}자의 문자열이어야 합니다.")
        if tag.strip() not in result:
            result.append(tag.strip())
    return result


def _author(data):
    """화면은 작성자를 보내지 않는다. 키가 없거나 빈 문자열이면 None, 예전 API처럼 주면 검증해서 쓴다.

    명시한 값은 먼저 타입·길이를 검사한다(JSON null·한도 초과 공백은 400).
    """
    if "author" not in data:
        return None
    value = data["author"]
    if not isinstance(value, str):
        raise ValidationError("작성자는 문자열이어야 합니다.")
    if len(value) > LIMITS["author"]:
        raise ValidationError(f"작성자는 {LIMITS['author']}자 이하여야 합니다.")
    return value.strip() or None


def validate_post(data, *, update=False):
    """작성과 수정이 같은 규칙을 쓴다. 본문은 Markdown 원문 그대로 둔다.

    작성자가 없으면 새 글은 DEFAULT_AUTHOR, 수정은 author 키를 빼서 저장된 작성자를 유지한다.
    """
    data = _object(data, POST_FIELDS)
    fields = {
        "title": _text(data, "title", LIMITS["title"], "제목").strip(),
        "body": _text(data, "body", LIMITS["body"], "본문"),
        "tags": _tags(data),
    }
    author = _author(data)
    if author is not None or not update:
        fields["author"] = author or DEFAULT_AUTHOR
    return fields


def validate_post_update(data):
    return validate_post(data, update=True)


def validate_comment(data):
    """화면에서는 note라고 부른다(저장 필드와 API 경로는 comments 그대로)."""
    data = _object(data, COMMENT_FIELDS)
    return {
        "author": _author(data) or DEFAULT_AUTHOR,
        "body": _text(data, "body", LIMITS["comment"], "note").strip(),
    }


def validate_comment_update(data):
    """note 수정은 내용만 바꾼다. 작성자는 바꿀 수 없으므로 author 필드도 거부한다."""
    data = _object(data, COMMENT_UPDATE_FIELDS)
    return {"body": _text(data, "body", LIMITS["comment"], "note").strip()}


def validate_question(data):
    """AI 도우미 질문(/api/rag/ask). 앞뒤 공백을 뺀 문자열을 돌려준다."""
    data = _object(data, QUESTION_FIELDS)
    return _text(data, "question", LIMITS["question"], "질문").strip()


def validate_explain(data):
    """상세 질문(/api/explain): (질문, 현재 글 ID 또는 None). 제목·태그는 받지 않고 서버가 ID로 읽는다."""
    data = _object(data, QUESTION_FIELDS | {"post_id"})
    post_id = data.get("post_id")
    if post_id is not None and (not isinstance(post_id, str) or not post_id):
        raise ValidationError("글 ID가 올바르지 않습니다.")
    return _text(data, "question", LIMITS["question"], "질문").strip(), post_id


def validate_note_draft(data):
    """초안 생성은 글 ID와 실제 질문·설명만 받으며, 본문은 서버에서 읽는다."""
    data = _object(data, {"post_id", "question", "answer"})
    post_id = data.get("post_id")
    if not isinstance(post_id, str) or not post_id:
        raise ValidationError("글 ID가 올바르지 않습니다.")
    question = _text(data, "question", LIMITS["question"], "질문").strip()
    answer = _text(data, "answer", 5000, "설명").strip()
    return question, answer, post_id


def validate_goal(data):
    """학습 목적(PUT /api/study/profile). 허용 값만 받는다(GOALS)."""
    from .study import GOALS
    data = _object(data, {"goal"})
    if data.get("goal") not in GOALS:
        raise ValidationError(f"학습 목적은 {', '.join(GOALS)} 중 하나여야 합니다.")
    return data["goal"]


def validate_interests(data):
    """관심사(PUT /api/study/interests): [{name, keywords}]. 이름은 필수·정규화 후 중복 금지, 키워드는 0개 이상.
    공백을 정리하고 빈 키워드·같은 관심사 안 중복 키워드는 지운다. 상한은 study.INTEREST_LIMITS."""
    from .study import INTEREST_LIMITS as L, normalize_term
    items = _object(data, {"interests"}).get("interests")
    if not isinstance(items, list) or len(items) > L["interests"]:
        raise ValidationError(f"관심사는 {L['interests']}개 이하 목록이어야 합니다.")
    cleaned, names = [], set()
    for item in items:
        if not isinstance(item, dict) or set(item) - {"name", "keywords"} or not isinstance(item.get("name"), str):
            raise ValidationError("관심사는 이름(name)과 키워드 목록(keywords)만 가질 수 있습니다.")
        name = " ".join(item["name"].split())
        if not name or len(name) > L["name"]:
            raise ValidationError(f"관심사 이름은 1~{L['name']}자여야 합니다.")
        if normalize_term(name) in names:
            raise ValidationError(f"관심사 이름이 겹칩니다: {name}")
        names.add(normalize_term(name))
        raw = item.get("keywords", [])
        if not isinstance(raw, list) or any(not isinstance(k, str) for k in raw):
            raise ValidationError("키워드는 문자열 목록이어야 합니다.")
        keywords, seen = [], set()
        for k in (" ".join(k.split()) for k in raw):
            if k and normalize_term(k) not in seen:
                seen.add(normalize_term(k))
                keywords.append(k)
        if len(keywords) > L["keywords"] or any(len(k) > L["keyword"] for k in keywords):
            raise ValidationError(f"키워드는 관심사마다 {L['keywords']}개, 각 {L['keyword']}자 이하여야 합니다.")
        cleaned.append({"name": name, "keywords": keywords})
    return cleaned


def validate_quiz_request(data):
    """퀴즈 요청(POST /api/study/quiz): 노트 ID 문자열과 선택 필드 section_index(0 이상 정수, 그 구간 한 문항).
    (post_id, section_index 또는 None)을 돌려준다."""
    data = _object(data, {"post_id", "section_index"})
    post_id = _text(data, "post_id", 100, "노트 ID")
    if "section_index" not in data:
        return post_id, None
    index = data["section_index"]
    if type(index) is not int or index < 0:
        raise ValidationError("section_index는 0 이상의 정수여야 합니다.")
    return post_id, index


def validate_check(data):
    """퀴즈 답변(POST /api/study/checks). verdict 등 판단 필드는 받지 않는다(서버 판단만 저장)."""
    data = _object(data, {"post_id", "question", "answer", "quiz_token", "section_index"})
    section_index = data.get("section_index")
    if section_index is not None and (type(section_index) is not int or section_index < 0):
        raise ValidationError("퀴즈 구간 번호가 올바르지 않습니다.")
    return {"post_id": _text(data, "post_id", 100, "노트 ID"),
            "question": _text(data, "question", LIMITS["question"], "퀴즈 질문"),
            "answer": _text(data, "answer", LIMITS["answer"], "답").strip(),
            "quiz_token": _text(data, "quiz_token", 4000, "퀴즈 확인값"), "section_index": section_index}
