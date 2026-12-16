"""구간 제목 표시(2026-12-16 요청 7): AI가 만들거나 화면에 보이는 구간 제목에서 선행 목차 번호(예: 2.2, 1.)만 뺀다.
3-way handshake처럼 개념 이름에 든 숫자와 '80 포트'처럼 번호인지 모호한 단일 숫자는 보존한다."""
import json

import pytest

from board.editor_ai import EditorSuggester
from board.sections import display_section_titles, quiz_sections, section_hash, strip_toc_number
from board.study import check_view, concept_board


@pytest.mark.parametrize("raw,expected", [
    ("2.2 TCP 연결", "TCP 연결"),
    ("2.2. TCP 연결", "TCP 연결"),
    ("1.2.3 흐름 제어", "흐름 제어"),
    ("1. 개요", "개요"),
    ("3) 정리", "정리"),
    ("3-way handshake", "3-way handshake"),
    ("2.2 3-way handshake", "3-way handshake"),
    ("80 포트", "80 포트"),
    ("HTTP/2 개요", "HTTP/2 개요"),
    ("1.", "1."),  # 번호만 있으면 빈 제목 대신 원문 유지
    ("2.2", "2.2"),
])
def test_strip_toc_number_removes_only_leading_outline_number(raw, expected):
    assert strip_toc_number(raw) == expected


def test_display_titles_strip_heading_and_ai_titles_but_keep_untitled():
    body = "## 2.2 3-way handshake\nSYN을 보낸다.\n\n## 3.1. 흐름 제어\n창 크기.\n"
    sections = quiz_sections(body)
    assert display_section_titles(sections) == ["3-way handshake", "흐름 제어"]
    plain = quiz_sections("도입 문단.")
    meta = {"titles": {section_hash(plain[0]): "1. 도입"}}
    assert display_section_titles(plain, meta) == ["도입"]
    assert display_section_titles(quiz_sections("헤딩 없는 본문")) == ["본문"]


def test_concept_board_rows_and_old_check_titles_are_displayed_without_outline_number():
    sections = quiz_sections("## 2.2 TCP\n내용\n")
    board = concept_board([], sections, "v")
    assert board["sections"][0]["title"] == "TCP"
    view = check_view({"_id": "c", "question": "q", "answer": "a", "verdict": "partial", "feedback": "f",
                       "created_at": "2026-12-16T00:00:00.000Z", "note_version": "v",
                       "section_index": 0, "section_total": 1, "section_title": "2.2 TCP"}, "v")
    assert view["section"]["title"] == "TCP"


class FakeChat:
    def __init__(self, response):
        self.response = response

    def generate(self, instruction, prompt):
        return self.response


def test_ai_generated_section_title_is_saved_without_outline_number():
    body = "도입 문단입니다."
    chat = FakeChat(json.dumps({"title": "TCP", "tags": [], "issues": [],
                                "sections": [{"index": 0, "title": "2.2 3-way handshake"}]}, ensure_ascii=False))
    result = EditorSuggester(chat).suggest("", body, [])
    assert [s["title"] for s in result["sections"]] == ["3-way handshake"]
