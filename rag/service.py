"""RAG 5단계 (4/4): 웹 서버에서 RAG를 쓰기 위한 포장. 무료 한도를 지키는 장치가 여기 있습니다.

- RagService: 임베딩, LLM, Chroma를 묶고 "분당 질문 수 제한"과 "같은 질문 캐시"를 붙입니다.
- 서버가 켜질 때가 아니라 첫 질문이 올 때 만듭니다 (키가 없어도 게시판은 떠야 하므로).
- 질문마다 컬렉션을 새로 엽니다. `python -m rag.index --full`로 컬렉션이 다시 만들어져도 옛 핸들 때문에 깨지지 않게 하려는 것
  (다른 프로세스가 색인한 내용은 서버를 다시 켜지 않아도 바로 보입니다).

한도 보호가 필요한 이유: 질문 하나가 Gemini 호출 2번(임베딩 1 + LLM 1)이고, 무료 티어는 분당·일일 한도가 있습니다.
"""
import os
import threading
import time
from collections import OrderedDict, deque
from typing import Callable

from rag.ask import answer_question
from rag.embedding import Embedder
from rag.llm import LLM
from rag.retrieve import validate_question


class NotConfigured(Exception):
    """키 없음, 종료된 모델 설정처럼 서버 설정 때문에 RAG를 쓸 수 없을 때."""


class RateLimited(Exception):
    """분당 질문 수를 넘었을 때. retry_after는 몇 초 뒤에 다시 가능한지."""

    def __init__(self, retry_after: int):
        super().__init__(f"질문이 너무 많습니다. 약 {retry_after}초 뒤에 다시 시도해 주세요.")
        self.retry_after = retry_after


def rate_limit_per_min() -> int:
    return int(os.getenv("RAG_RATE_LIMIT_PER_MIN", "10"))


def cache_ttl() -> float:
    return float(os.getenv("RAG_CACHE_TTL_SEC", "600"))


class RagService:
    def __init__(self, embedder: Embedder, llm: LLM, open_col: Callable[[Embedder], object],
                 limit_per_min: int | None = None, ttl: float | None = None,
                 clock: Callable[[], float] = time.monotonic, max_cache: int = 200):
        self.embedder, self.llm, self._open_col = embedder, llm, open_col
        self.limit = rate_limit_per_min() if limit_per_min is None else limit_per_min
        self.ttl = cache_ttl() if ttl is None else ttl
        self._clock = clock
        self._max_cache = max_cache
        self._calls: deque[float] = deque()                       # 최근 1분 안에 실제로 외부 호출한 질문들의 시각
        self._cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._lock = threading.Lock()                             # Flask는 요청을 동시에 처리할 수 있음

    @staticmethod
    def _key(question: str) -> str:
        return " ".join(question.split()).lower()                 # 띄어쓰기, 대소문자 차이는 같은 질문으로 봄

    def ask(self, question: str) -> dict:
        question = validate_question(question)     # 잘못된 질문은 제한 횟수도 쓰지 않고 바로 거절
        key = self._key(question)
        now = self._clock()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:                              # ① 캐시: 외부 호출도, 제한 횟수도 쓰지 않음
                return {**hit[1], "cached": True}
            while self._calls and now - self._calls[0] >= 60:     # ② 분당 제한: 1분 지난 기록은 버림
                self._calls.popleft()
            if self.limit and len(self._calls) >= self.limit:
                raise RateLimited(max(1, int(60 - (now - self._calls[0])) + 1))
            self._calls.append(now)

        # ③ 실제 답변 (Gemini 호출 2번). 오류는 그대로 올라가서 API가 응답으로 바꿈
        result = answer_question(question, self.embedder, self._open_col(self.embedder), self.llm)

        with self._lock:                                          # ④ 성공한 응답만 캐시 (오류는 캐시하지 않음)
            self._cache[key] = (self._clock() + self.ttl, result)
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_cache:
                self._cache.popitem(last=False)
        return {**result, "cached": False}
