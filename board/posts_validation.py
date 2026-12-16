"""게시글·note(저장 필드 comments)·AI 도우미 질문 입력 검증. HTTP와 저장소를 모르며, 잘못된 입력은 ValidationError로 알린다."""

import re
from datetime import date

# 로그인 연결 전 작성자 기본값. 로그인을 붙이면 이 값 대신 세션 사용자 이름을 넣는 자리다.
DEFAULT_AUTHOR = "unknown"

LIMITS = {"title": 200, "body": 50000, "author": 50, "tag": 30, "tags": 3, "comment": 5000, "question": 1000, "answer": 5000}

POST_FIELDS = {"title", "body", "author", "tags", "section_titles", "comment_sections", "reviewed_comment_ids"}
SECTION_TITLE_LIMIT = 40  # AI 구간 제목·[Note] 제목 상한(구현 기본값)
_HASH = re.compile(r"[0-9a-f]{64}")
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
        raise ValidationError(f"Page Flags는 {LIMITS['tags']}개 이하의 문자열 배열이어야 합니다.")
    result = []
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip() or len(tag.strip()) > LIMITS["tag"]:
            raise ValidationError(f"각 Page Flag는 1~{LIMITS['tag']}자의 문자열이어야 합니다.")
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


def _section_label(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > SECTION_TITLE_LIMIT or "\n" in value:
        raise ValidationError(f"{label}은(는) 줄바꿈 없는 1~{SECTION_TITLE_LIMIT}자 문자열이어야 합니다.")
    return value.strip()


def _section_fields(data):
    """AI 점검이 준 구간 제목({구간 지문: 제목})·note 분류({note id: {section: 지문} | {title: "[Note] …"}}). 선택 필드.
    현재 본문·note와 맞는지는 저장 직전 sections.build_section_meta가 거른다."""
    fields = {}
    if "section_titles" in data:
        titles = data["section_titles"]
        if not isinstance(titles, dict) or len(titles) > 100 or any(not isinstance(k, str) or not _HASH.fullmatch(k) for k in titles):
            raise ValidationError("구간 제목은 구간 지문을 키로 하는 객체여야 합니다.")
        fields["section_titles"] = {k: _section_label(v, "구간 제목") for k, v in titles.items()}
    if "comment_sections" in data:
        notes = data["comment_sections"]
        if not isinstance(notes, dict) or len(notes) > 200:
            raise ValidationError("Sticky Memo 구간 분류는 Sticky Memo ID를 키로 하는 객체여야 합니다.")
        result = {}
        for cid, target in notes.items():
            if not isinstance(cid, str) or not 0 < len(cid) <= 64 or not isinstance(target, dict):
                raise ValidationError("Sticky Memo 구간 분류가 올바르지 않습니다.")
            # 분류마다 점검 당시 note 내용 지문(body_hash)과, 구간이면 점검 당시 구간 번호·지문을 함께 받는다.
            is_hash = lambda v: isinstance(v, str) and bool(_HASH.fullmatch(v))  # noqa: E731
            section = (set(target) == {"section", "section_index", "body_hash"} and is_hash(target["section"])
                       and type(target["section_index"]) is int and target["section_index"] >= 0)
            title = (set(target) == {"title", "body_hash"} and isinstance(target["title"], str)
                     and target["title"].startswith("[Note] ") and target["title"][7:].strip())
            if not (section or title) or not is_hash(target["body_hash"]):
                raise ValidationError("Sticky Memo 구간 분류가 올바르지 않습니다.")
            result[cid] = dict(target) if section else {"title": _section_label(target["title"], "Sticky Memo 구간 제목"),
                                                         "body_hash": target["body_hash"]}
        fields["comment_sections"] = result
    if "reviewed_comment_ids" in data:
        # 이번 점검이 실제로 본 note ID: 이 안에서 분류가 없으면 해제, 밖의 기존 분류는 보존한다.
        reviewed = data["reviewed_comment_ids"]
        if (not isinstance(reviewed, list) or len(reviewed) > 200
                or any(not isinstance(c, str) or not 0 < len(c) <= 64 for c in reviewed)):
            raise ValidationError("점검한 Sticky Memo ID 목록이 올바르지 않습니다.")
        fields["reviewed_comment_ids"] = reviewed
    return fields


def validate_post(data, *, update=False):
    """작성과 수정이 같은 규칙을 쓴다. 본문은 Markdown 원문 그대로 둔다.

    작성자가 없으면 새 글은 DEFAULT_AUTHOR, 수정은 author 키를 빼서 저장된 작성자를 유지한다.
    """
    data = _object(data, POST_FIELDS)
    fields = {
        "title": _text(data, "title", LIMITS["title"], "제목").strip(),
        "body": _text(data, "body", LIMITS["body"], "본문"),
        "tags": _tags(data),
        **_section_fields(data),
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
        "body": _text(data, "body", LIMITS["comment"], "Sticky Memo").strip(),
    }


def validate_comment_update(data):
    """note 수정은 내용만 바꾼다. 작성자는 바꿀 수 없으므로 author 필드도 거부한다."""
    data = _object(data, COMMENT_UPDATE_FIELDS)
    return {"body": _text(data, "body", LIMITS["comment"], "Sticky Memo").strip()}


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


def validate_quiz_request(data):
    """퀴즈 요청(POST /api/study/quiz): 노트 ID 문자열과 선택 필드 section_index(0 이상 정수, 그 구간 한 문항).
    (post_id, section_index 또는 None)을 돌려준다."""
    data = _object(data, {"post_id", "section_index"})
    post_id = _text(data, "post_id", 100, "Notebook ID")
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
    return {"post_id": _text(data, "post_id", 100, "Notebook ID"),
            "question": _text(data, "question", LIMITS["question"], "퀴즈 질문"),
            "answer": _text(data, "answer", LIMITS["answer"], "답").strip(),
            "quiz_token": _text(data, "quiz_token", 4000, "퀴즈 확인값"), "section_index": section_index}


SEARCH_FIELDS = {"q", "tag", "from", "to", "limit"}
SEARCH_KEYWORD_LIMIT, SEARCH_MAX_RESULTS, SEARCH_DEFAULT_RESULTS = 100, 50, 20
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _one(params, key):
    values = params.get(key) or []
    if len(values) > 1:
        raise ValidationError(f"{key}는 한 번만 줄 수 있습니다.")
    return values[0] if values else None


def _date(value, label):
    try:
        if not isinstance(value, str) or not _DATE.fullmatch(value):
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{label}은(는) YYYY-MM-DD 형식의 날짜여야 합니다.") from None


def validate_search(params):
    """Notebook 검색 조건(GET /api/posts/search, MCP search_notes 공통). params: {키: [값, ...]}.
    q: 키워드(제목·본문·Sticky Memo, 100자 이하), tag: Page Flags(모두 포함, 3개 이하), from/to: KST 날짜(포함), limit: 1~50.
    {"q", "tags", "from", "to", "limit"}를 돌려준다(없는 조건은 None·빈 목록)."""
    unknown = set(params) - SEARCH_FIELDS
    if unknown:
        raise ValidationError(f"알 수 없는 검색 조건: {', '.join(sorted(unknown))}")
    q = _one(params, "q")
    if q is not None:
        if not isinstance(q, str) or not q.strip() or len(q.strip()) > SEARCH_KEYWORD_LIMIT:
            raise ValidationError(f"키워드는 비어 있지 않은 {SEARCH_KEYWORD_LIMIT}자 이하 문자열이어야 합니다.")
        q = q.strip()
    tags = _tags({"tags": list(params.get("tag") or [])})
    start = _one(params, "from")
    end = _one(params, "to")
    start = start and _date(start, "시작 날짜")
    end = end and _date(end, "끝 날짜")
    if start and end and start > end:
        raise ValidationError("시작 날짜가 끝 날짜보다 늦습니다.")
    limit = _one(params, "limit")
    if limit is None:
        limit = SEARCH_DEFAULT_RESULTS
    elif type(limit) is int or (isinstance(limit, str) and re.fullmatch(r"[0-9]{1,3}", limit)):  # ASCII 숫자만(² 등 제외)
        limit = int(limit)
    else:
        limit = 0
    if not 1 <= limit <= SEARCH_MAX_RESULTS:
        raise ValidationError(f"limit은 1~{SEARCH_MAX_RESULTS} 사이 정수여야 합니다.")
    return {"q": q, "tags": tags, "from": start, "to": end, "limit": limit}
