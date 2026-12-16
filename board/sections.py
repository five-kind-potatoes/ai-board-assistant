"""노트 본문 구간 분할(퀴즈 구간 = RAG 본문 조각의 상위 단위). 퀴즈 기록의 section_index가 이 순서를 가리키므로
규칙을 바꾸면 기존 기록의 의미가 바뀐다. Flask·DB를 모르며 study·rag_documents가 함께 쓴다."""
import hashlib
import re

SECTION_LIMIT = 2400  # LLM 한 번에 건네는 구간 상한(구현 기본값)
# 구간 규칙 버전: note_version에 들어가, 규칙이 바뀌면 제목·본문이 그대로여도 옛 퀴즈 기록·확인값이 새 구간에 쓰이지 않는다.
SECTION_RULE_VERSION = "format-merge-v1"
HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
THEMATIC_BREAK = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")  # Markdown 구분선(---, ***, ___, - - -)


def is_format_line(line):
    """질문 근거가 없는 형식 줄: 빈 줄·헤딩·구분선. 펜스 안 줄은 호출자가 내용으로 본다."""
    return not line.strip() or bool(HEADING.match(line)) or bool(THEMATIC_BREAK.match(line.rstrip("\r\n")))


def step_fence(fence, line):
    """코드 펜스 상태 한 줄 진행: (다음 펜스 상태, 이 줄이 펜스 표시인지). 구간 분할과 RAG 구역 추적이 같은 규칙을 쓴다."""
    marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
    if marker:
        if fence is None:
            fence = marker.group(1)
        elif (marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence)
              and not marker.group(2).strip()):
            fence = None
    return fence, bool(marker)


def quiz_sections(body):
    """Markdown의 실제 헤딩(펜스 밖)으로 나눈 뒤 큰 구간은 문장/단어 경계에서 분할한다."""
    headings = []
    lines, fence = [], None
    for line in body.splitlines(keepends=True):
        fence, marker = step_fence(fence, line)
        if fence is None and not marker and re.match(r"^ {0,3}#{1,6}(?:\s|$)", line):
            # 제목·구분선만 있는 빈 장은 다음 실제 내용과 합쳐 질문 근거 없는 구간을 만들지 않는다.
            has_content = any(not is_format_line(part) for part in lines)
            if has_content:
                headings.append("".join(lines))
                lines = []
        lines.append(line)
    if lines:
        headings.append("".join(lines))
    parts = []
    for heading in headings:
        # 문장 경계 우선, 긴 단일 문장은 공백 경계, 공백 없는 거대 토큰만 문자 경계.
        rest = heading
        while len(rest) > SECTION_LIMIT:
            window = rest[:SECTION_LIMIT]
            candidates = [m.end() for m in re.finditer(r"(?:[.!?。]\s+|\n)", window)]
            cut = candidates[-1] if candidates else window.rfind(" ") + 1
            if cut < SECTION_LIMIT // 3:
                cut = SECTION_LIMIT
            parts.append(rest[:cut])
            rest = rest[cut:]
        if rest:
            parts.append(rest)
    return _merge_format_only(parts) or [body]


def _merge_format_only(parts):
    """형식 줄(빈 줄·헤딩·구분선)만 있는 조각은 글자를 그대로 둔 채 다음 조각 앞에, 마지막이면 앞 조각 뒤에 붙인다.
    짧아도 실제 내용(문장·코드·이미지 등)이 있으면 합치지 않는다. 상한 초과는 붙인 형식 글자만큼만 생긴다."""
    merged, carry, fence = [], "", None
    for part in parts:
        format_only = True
        for line in part.splitlines():
            inside = fence is not None
            fence, marker = step_fence(fence, line)
            format_only = format_only and not inside and not marker and is_format_line(line)
        if format_only:
            carry += part
        else:
            merged.append(carry + part)
            carry = ""
    if carry:
        if merged:
            merged[-1] += carry
        else:
            merged.append(carry)
    return merged


def heading_title(body):
    # 빈 장의 제목이 뒤따를 수 있어 실제 내용 직전의 마지막 헤딩을 표시한다. 앞의 구분선은 건너뛴다.
    title = None
    for line in body.splitlines():
        if not line.strip() or THEMATIC_BREAK.match(line):
            continue
        match = re.match(r"^ {0,3}#{1,6}\s+([^\n]+)", line)
        if not match:
            break
        title = match.group(1).strip().rstrip("# ")
    return title


def section_title(body):
    return heading_title(body) or UNTITLED


UNTITLED = "본문"
NOTE_PREFIX = "[Note] "


def section_hash(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


# section_meta(게시글 필드, AI 점검 결과를 저장 때 함께 받음): 구간 경계·section_index는 바꾸지 않고 표시 제목만 더한다.
#   titles: {헤딩 없는 구간의 내용 지문: AI 제목}  — 그 구간 내용이 바뀌면 지문이 달라져 '본문'으로 돌아간다.
#   comments: {note id: {"body_hash", "section_index", "section": 그 번호 구간의 지문} | {"body_hash", "title": "[Note] …"}}
#     body_hash는 AI가 점검한 당시 note 내용 지문, section은 점검 당시 그 번호 구간의 지문이다. 지금 note·그 번호 구간이
#     다르면 분류를 버린다(같은 내용 구간이 여럿이어도 다른 번호로 옮기지 않는다).
def section_titles(sections, meta=None):
    titles = (meta or {}).get("titles") or {}
    return [heading_title(s) or titles.get(section_hash(s), UNTITLED) for s in sections]


# 선행 목차 번호: '2.2 ', '1.2.3. '(여러 단계) 또는 '1. ', '3) '. '3-way'처럼 붙은 숫자와 '80 포트'처럼 모호한 단일 숫자는 둔다.
_TOC_NUMBER = re.compile(r"^(?:\d+(?:\.\d+)+\.?|\d+[.)])\s+")


def strip_toc_number(title):
    """표시용 구간 제목에서 선행 목차 번호만 뺀다. 번호만 남는 제목은 원문 그대로."""
    return _TOC_NUMBER.sub("", title, count=1).strip() or title


def display_section_titles(sections, meta=None):
    """화면·퀴즈 기록·MCP에 보이는 구간 제목. 색인 지문은 section_titles 원문을 그대로 쓴다(재색인 불필요)."""
    return [strip_toc_number(t) for t in section_titles(sections, meta)]


def build_section_meta(body, comments, titles, comment_map):
    """저장 직전 현재 본문·note로 거른 section_meta. 지금 헤딩 없는 구간의 지문, 지금 있는 사람 note만 남긴다."""
    sections = quiz_sections(body)
    untitled = {section_hash(s) for s in sections if heading_title(s) is None}
    bodies = {c["id"]: c["body"] for c in comments if c.get("id") and c["author"] != "AI"}
    kept = {}
    for cid, target in (comment_map or {}).items():
        # 점검 당시 note 지문이 지금 note와 같아야 한다. 저장 시점 지문으로 옛 분류를 새로 승인하지 않는다.
        if cid not in bodies or target.get("body_hash") != section_hash(bodies[cid]):
            continue
        if "section" in target and _section_at(sections, target) is None:
            continue
        kept[cid] = dict(target)
    return {"titles": {h: t.strip() for h, t in (titles or {}).items() if h in untitled}, "comments": kept}


def _section_at(sections, target):
    index = target.get("section_index")
    if type(index) is not int or not 0 <= index < len(sections) or section_hash(sections[index]) != target.get("section"):
        return None
    return index


def comment_sections(post):
    """note id → RAG 조각 메타({section_index, section_title} 또는 [Note] 새 구간의 {section_title}). 낡은 분류는 뺀다."""
    meta = post.get("section_meta") or {}
    if not meta.get("comments"):
        return {}
    sections = quiz_sections(post["body"])
    titles = section_titles(sections, meta)
    result = {}
    for c in post.get("comments", []):
        target = meta["comments"].get(c.get("id"))
        if not target or target.get("body_hash") != section_hash(c["body"]):
            continue
        if "title" in target:
            result[c["id"]] = {"section_title": target["title"]}
        elif (i := _section_at(sections, target)) is not None:
            result[c["id"]] = {"section_index": i, "section_title": titles[i]}
    return result
