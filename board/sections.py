"""노트 본문 구간 분할(퀴즈 구간 = RAG 본문 조각의 상위 단위). 퀴즈 기록의 section_index가 이 순서를 가리키므로
규칙을 바꾸면 기존 기록의 의미가 바뀐다. Flask·DB를 모르며 study·rag_documents가 함께 쓴다."""
import re

SECTION_LIMIT = 2400  # LLM 한 번에 건네는 구간 상한(구현 기본값)


def quiz_sections(body):
    """Markdown의 실제 헤딩(펜스 밖)으로 나눈 뒤 큰 구간은 문장/단어 경계에서 분할한다."""
    headings = []
    lines, fence = [], None
    for line in body.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif (marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence)
                  and not marker.group(2).strip()):
                fence = None
        if fence is None and marker is None and re.match(r"^ {0,3}#{1,6}(?:\s|$)", line):
            # 제목만 있는 빈 장은 다음 실제 내용과 합쳐 질문 근거 없는 구간을 만들지 않는다.
            has_content = any(part.strip() and not re.match(r"^ {0,3}#{1,6}(?:\s|$)", part) for part in lines)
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
    return parts or [body]


def section_title(body):
    # 빈 장의 제목이 뒤따를 수 있어 실제 내용 직전의 마지막 헤딩을 표시한다.
    title = None
    for line in body.splitlines():
        if not line.strip():
            continue
        match = re.match(r"^ {0,3}#{1,6}\s+([^\n]+)", line)
        if not match:
            break
        title = match.group(1).strip().rstrip("# ")
    return title or "본문"
