"""게시글 → RAG 문서 변환과 chunk 분할. Flask·MongoDB·Chroma를 모르며, 입력은 id·title·body·tags·comments를 가진 dict다."""
import hashlib
import json
import re

from .sections import THEMATIC_BREAK, UNTITLED, comment_sections, quiz_sections, section_titles, step_fence

FENCE = re.compile(r"^\s*(```|~~~)")
STARTS_WITH_HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
# ARCHITECTURE.md 6장 chunk 분할 규칙. 길이는 앞머리를 뺀 조각 내용의 글자 수다.
MAX_CHARS, OVERLAP_CHARS = 1200, 200
# 조각 규칙 버전: 지문에 넣어 규칙만 바뀌어도 재색인이 기존 조각을 unchanged로 남기지 않게 한다.
CHUNK_RULE_VERSION = "quiz-sections-v3"  # v3: 형식만 있는 구간을 인접 구간에 합친다(section_index가 바뀔 수 있음)


def post_to_documents(post):
    """본문 문서 하나와 댓글마다 문서 하나. 모두 출처(게시글 ID·제목)를 가진다."""
    source = {"post_id": post["id"], "title": post["title"]}
    tags = list(post.get("tags", []))
    docs = [{**source, "kind": "body", "tags": tags, "content": post["body"],
             "text": _head(post["title"], tags=tags) + post["body"]}]
    for c in post.get("comments", []):
        if c["author"] == "AI":
            continue  # 일반 설명을 다시 RAG 근거로 쓰지 않는다.
        docs.append({**source, "kind": "comment", "author": c["author"], "comment_id": c.get("id"), "content": c["body"],
                     "text": _head(post["title"], author=c["author"]) + c["body"]})
    return docs


def post_to_chunks(post):
    """본문은 퀴즈 구간(quiz_sections)마다 그 안에서만 MAX_CHARS·OVERLAP_CHARS로 나누고(구간을 넘는 병합·겹침 없음),
    댓글은 댓글마다 따로 조각을 만든다. 본문 조각은 section_index(퀴즈 기록과 같은 순번)·section_title을 갖는다.
    section은 앞머리 `구역:`에 쓰는 가장 가까운 실제 헤딩(나뉜 뒷조각은 부모 헤딩, 헤딩 전 서론은 빈 문자열)이다."""
    chunks = []
    notes = comment_sections(post)  # AI 점검으로 분류된 note: 그 구간 번호·제목 또는 [Note] 새 구간 제목
    for doc in post_to_documents(post):
        if doc["kind"] == "body":
            parts, heading, fence = [], "", None
            sections = quiz_sections(doc["content"])
            for index, (part, title) in enumerate(zip(sections, section_titles(sections, post.get("section_meta")))):
                first_line = next((line for line in part.splitlines() if line.strip() and not THEMATIC_BREAK.match(line)), "")
                if fence is None and STARTS_WITH_HEADING.match(first_line):
                    heading = title
                if part.strip():
                    # 헤딩 전 서론은 AI 제목이 있으면 그것을 구역으로 쓴다(검색 앞머리 보강).
                    section = heading or (title if title != UNTITLED else "")
                    parts.append((section, part.strip(), {"section_index": index, "section_title": title}))
                # 퀴즈 분할은 긴 펜스의 중간에서도 일어나므로 다음 구간까지 펜스 상태를 유지한다.
                for line in part.splitlines():
                    fence, _ = step_fence(fence, line)
        else:
            extra = notes.get(doc["comment_id"], {})
            parts = [(extra.get("section_title", ""), doc["content"], extra)]
        for section, content, extra in [(s, piece, x) for s, text, x in parts for piece in _split(text)]:
            head = _head(doc["title"], section, doc.get("tags"), doc.get("author"))
            chunks.append({"id": f"{doc['post_id']}:{len(chunks)}", "post_id": doc["post_id"],
                           "title": doc["title"], "kind": doc["kind"], "section": section,
                           "content": content, "text": head + content, **extra})
    return chunks


def fingerprint(post):
    """색인한 내용과 조각 규칙 버전의 지문. 댓글 추가는 updated_at을 바꾸지 않으므로 시각 대신 내용으로 비교한다."""
    data = [post["title"], post["body"], list(post.get("tags", [])),
            [[c["author"], c["body"]] for c in post.get("comments", []) if c["author"] != "AI"], CHUNK_RULE_VERSION]
    meta = post.get("section_meta") or {}
    if meta.get("titles") or meta.get("comments"):
        # 저장된 메타가 아니라 지금 실제로 적용되는 제목·note별 분류(note ID 포함)를 넣는다: note를 지우고 같은 내용으로
        # 다시 써 분류가 사라져도 지문이 달라져 재색인이 고친다. 메타 없는 기존 글의 지문은 그대로 둔다.
        data.append([section_titles(quiz_sections(post["body"]), meta), comment_sections(post)])
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def _split(text):
    """MAX_CHARS를 넘는 구역을 문단 경계에서 나눈다."""
    if len(text) <= MAX_CHARS:
        return [text]
    pieces, current = [], ""
    for unit in _units(text):
        joined = f"{current}\n\n{unit}" if current else unit
        if len(joined) <= MAX_CHARS:
            current = joined
            continue
        pieces.append(current)
        # 앞 조각 끝 약 OVERLAP_CHARS자를 이어 붙인다. 다음 문단이 커서 자리가 모자라면 겹침을 줄인다.
        tail = _tail(current, min(OVERLAP_CHARS, MAX_CHARS - len(unit) - 2))
        current = f"{tail}\n\n{unit}" if tail else unit
    pieces.append(current)
    return pieces


def _tail(text, size):
    """text 끝 size자 이하. 단어 중간에서 시작하지 않도록 첫 공백 뒤부터 쓴다."""
    if size <= 0:
        return ""
    tail = text[-size:]
    cut = len(tail) - len(tail.lstrip()) if tail[:1].isspace() else tail.find(" ") + 1
    return tail[cut:] if 0 < cut < len(tail) // 2 else tail


def _units(text):
    """빈 줄로 나눈 문단. 코드 블록 안의 빈 줄에서는 나누지 않는다.
    너무 긴 문단(코드 블록 포함)은 줄 단위로, 그래도 길면 글자 수로 자른다."""
    blocks, lines, in_code = [], [], False
    for line in text.split("\n"):
        if FENCE.match(line):
            in_code = not in_code
        if not line.strip() and not in_code:
            if lines:
                blocks.append("\n".join(lines))
            lines = []
        else:
            lines.append(line)
    if lines:
        blocks.append("\n".join(lines))
    return [unit for block in blocks for unit in _cut(block)]


def _cut(block):
    if len(block) <= MAX_CHARS:
        return [block]
    parts, current = [], ""
    for line in block.split("\n"):
        for i in range(0, max(len(line), 1), MAX_CHARS):
            seg = line[i:i + MAX_CHARS]
            joined = f"{current}\n{seg}" if current else seg
            if len(joined) <= MAX_CHARS:
                current = joined
            else:
                parts.append(current)
                current = seg
    parts.append(current)
    return parts


def _head(title, section="", tags=None, author=None):
    """조각 앞머리: 본문만으로 주제가 드러나지 않을 때를 위해 제목 정보를 함께 벡터로 만든다."""
    lines = [f"제목: {title}"]
    if section:
        lines.append(f"구역: {section}")
    if tags:
        lines.append(f"태그: {', '.join(tags)}")
    if author:
        lines.append(f"댓글 작성자: {author}")
    return "\n".join(lines) + "\n\n"
