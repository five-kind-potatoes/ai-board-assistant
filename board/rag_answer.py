"""RAG 답변: 질문으로 조각을 찾아 기준 점수로 거르고, 남은 조각만 context로 LLM에 넘긴다.
Flask를 모르며 검색(index)과 LLM(chat)은 주입받는다. 자동 테스트는 가짜를 넣는다."""
import re

from google.genai import types

from .rag_index import gemini_client
from .rendering import render_markdown

TOP_K = 5         # 가져올 조각 수
MAX_SOURCES = 3   # 참고 글 수
NO_GROUNDS = "게시판 글에서 이 질문에 답할 근거를 찾지 못했습니다. 질문을 바꾸거나 관련 글을 먼저 작성해 보세요."
INSTRUCTION = (
    "너는 개인 학습 게시판의 AI 도우미다. 사용자 질문에 한국어로 답한다. "
    "아래 context(게시판 글 조각)에 있는 내용만 근거로 삼는다. "
    "context 밖의 내용은 지어내지 말고, context만으로 답할 수 없으면 모른다고 답한다."
)
BRIEF_NONE = "NO_GROUNDS"
BRIEF_MAX = 300  # 두 문장으로 줄여도 이보다 길면 짧은 안내가 아니다
BRIEF_INSTRUCTION = (
    "너는 개인 학습 게시판의 AI 도우미다. 아래 context(게시판 글 조각)에 있는 내용만 근거로, "
    "사용자 질문에 한국어 1~2문장(200자 이내)으로 짧게 답한다. Markdown 기호·목록·코드 표기 없이 평문으로 쓴다. "
    "context 밖의 내용은 지어내지 않는다. context만으로 답할 수 없으면 다른 말 없이 " + BRIEF_NONE + "만 출력한다."
)
GENERAL_INSTRUCTION = (
    "너는 학습 보조자다. 질문에 한국어로 일반적인 개념 설명을 간결하게 제공하라. "
    "이 설명은 게시판 노트로 검증된 근거가 아니며, 노트의 내용이나 출처를 알고 있는 것처럼 말하지 마라. "
    "확실하지 않은 내용은 불확실하다고 밝히고, 사실을 지어내지 마라. "
    "답변은 4000자 이하로 작성하라."
)

TOPIC_HINT = (
    "참고 힌트 — 사용자가 지금 보고 있는 노트(정답 근거가 아니다. 질문 속 모호한 용어를 해석할 때만 쓴다. "
    "질문이 명확하면 질문을 우선하고 이 노트 주제로 억지로 연결하지 마라):\n제목: {title}\n태그: {tags}\n\n"
)


class RagUnavailable(Exception):
    """embedding·검색·LLM 호출이 실패했다. API는 503으로 알린다."""


class GeminiChat:
    def __init__(self, model, api_key=None, client=None):
        self._model = model
        self._client = client or gemini_client(api_key)

    def generate(self, instruction, prompt):
        res = self._client.models.generate_content(
            model=self._model, contents=prompt,
            config=types.GenerateContentConfig(system_instruction=instruction))
        return res.text or ""


class GeneralExplainer:
    """노트 상세 패널용: 검색·embedding 없이 질문만 LLM에 보내 일반 설명을 만든다."""

    def __init__(self, chat):
        self._chat = chat

    def explain(self, question, topic=None):
        """{"answer", "answer_html"}. topic({"title", "tags"})은 모호한 용어 해석 힌트로만 넣는다.
        LLM 실패·빈 답변은 RagUnavailable."""
        prompt = f"질문: {question}"
        if topic:
            prompt = (TOPIC_HINT.format(title=topic["title"], tags=", ".join(topic["tags"]) or "없음") + prompt)
        try:
            answer = self._chat.generate(GENERAL_INSTRUCTION, prompt).strip()
        except Exception as e:
            raise RagUnavailable("일반 설명 LLM 호출 실패") from e
        if not answer:
            raise RagUnavailable("LLM이 빈 일반 설명을 돌려줬다")
        return {"answer": answer, "answer_html": render_markdown(answer)}


class RagAnswerer:
    def __init__(self, index, chat, min_score, top_k=TOP_K, max_sources=MAX_SOURCES):
        self._index, self._chat = index, chat
        self._min_score, self._top_k, self._max_sources = min_score, top_k, max_sources

    def _context(self, question):
        """(참고 글, 그 글들의 조각). 기준 점수는 조각마다 적용하고, 남은 조각을 글 단위로 묶어 최고 점수 순으로 고른다."""
        try:
            hits = self._index.search(question, self._top_k)
        except Exception as e:
            raise RagUnavailable("질문 embedding·검색 실패") from e
        kept = sorted((h for h in hits if h["score"] >= self._min_score), key=lambda h: -h["score"])
        sources = []
        for h in kept:
            if len(sources) < self._max_sources and h["post_id"] not in [s["id"] for s in sources]:
                sources.append({"id": h["post_id"], "title": h["title"], "section": h.get("section", "")})
        ids = {s["id"] for s in sources}
        return sources, [h for h in kept if h["post_id"] in ids]

    def brief(self, question):
        """Agent 근거 질문: {"answer", "grounded", "sources": [{"id", "title", "section"}]}. ask와 같은 근거·출처 정책으로
        context만 근거 삼은 1~2문장 평문. 조각이 없거나 모델이 근거 부족(BRIEF_NONE)이라 하면 출처 없이 grounded=False.
        LLM 실패·빈 답·지나치게 긴 답은 RagUnavailable(자르거나 지어내지 않는다)."""
        sources, context = self._context(question)
        if not context:
            return {"answer": "", "grounded": False, "sources": []}
        try:
            raw = self._chat.generate(BRIEF_INSTRUCTION, _prompt(context, question)).strip()
        except Exception as e:
            raise RagUnavailable("짧은 근거 안내 LLM 호출 실패") from e
        if BRIEF_NONE in raw:
            return {"answer": "", "grounded": False, "sources": []}
        answer = _two_sentences(raw)
        if not answer or len(answer) > BRIEF_MAX:
            raise RagUnavailable("짧은 근거 안내가 비었거나 너무 길다")
        return {"answer": answer, "grounded": True, "sources": sources}

    def ask(self, question):
        """{"answer", "answer_html", "grounded", "sources": [{"id", "title"}]}. 외부 호출 실패는 RagUnavailable.
        answer_html은 게시글 상세와 같은 변환기로 만든다(원문 HTML escape·위험 링크 차단)."""
        sources, context = self._context(question)
        sources = [{"id": s["id"], "title": s["title"]} for s in sources]  # 기존 응답 형식 유지
        if not context:
            return _result(NO_GROUNDS, False, [])
        prompt = _prompt(context, question)
        try:
            answer = self._chat.generate(INSTRUCTION, prompt).strip()
        except Exception as e:
            raise RagUnavailable("LLM 호출 실패") from e
        if not answer:
            raise RagUnavailable("LLM이 빈 답변을 돌려줬다")
        return _result(answer, True, sources)

    def ask_with_general(self, question):
        """근거 답변과 일반 설명을 별도 필드로 보낸다. 일반 설명은 검색 근거로 취급하지 않는다."""
        result = self.ask(question)
        try:
            general = GeneralExplainer(self._chat).explain(question)
        except RagUnavailable:
            # 일반 설명의 장애가 이미 생성한 RAG 답변을 가리지 않게 한다.
            return {**result, "general_answer": "", "general_answer_html": "", "general_error": "일반 설명을 만들지 못했습니다."}
        return {**result, "general_answer": general["answer"], "general_answer_html": general["answer_html"]}


def _prompt(context, question):
    return "context:\n\n" + "\n\n".join(f"[{i}]\n{h['text']}" for i, h in enumerate(context, 1)) + f"\n\n질문: {question}"


def _two_sentences(text):
    """Markdown 강조·목록·헤딩 기호를 지운 평문의 앞 두 문장."""
    plain = re.sub(r"(?m)^\s*(?:#{1,6}|[-*+]|\d+\.)\s+", "", text)
    plain = " ".join(re.sub(r"\*\*|__|`", "", plain).split())
    return " ".join(re.split(r"(?<=[.!?])\s+", plain)[:2])


def _result(answer, grounded, sources):
    return {"answer": answer, "answer_html": render_markdown(answer), "grounded": grounded, "sources": sources}
