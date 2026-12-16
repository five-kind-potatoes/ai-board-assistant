"""Agent 3단계 (1/3): 대화 기록 (결정 9).

- 세션 ID(브라우저가 만든 임의 문자열)마다 최근 MAX_TURNS턴만 메모리에 둡니다 (deque가 오래된 것을 자동으로 버림).
- 한 턴 = (질문, 최종 답변)만. tool 결과는 넣지 않습니다: 다음 질문에 옛 시세가 섞이지 않게,
  그리고 입력 토큰(무료 한도)을 아끼려고. 필요하면 Agent가 tool을 다시 부르면 됩니다.
- TTL_SEC 동안 질문이 없으면 그 세션 기록을 지웁니다. 서버를 다시 켜면 모두 사라집니다 (DB에 저장하지 않음).
- "AI로 점검"은 초안 1개를 보는 일이라 기록을 쓰지 않습니다 (service.py).
"""
import threading
import time
from collections import OrderedDict, deque
from typing import Callable

MAX_TURNS = 5
ANSWER_CHARS = 500
TTL_SEC = 30 * 60
MAX_SESSIONS = 500                     # 메모리 보호: 세션이 이보다 많으면 가장 오래 안 쓴 것부터 지움


class ConversationStore:
    def __init__(self, max_turns: int = MAX_TURNS, ttl: float = TTL_SEC, max_sessions: int = MAX_SESSIONS,
                 clock: Callable[[], float] = time.monotonic):
        self.max_turns, self.ttl, self.max_sessions, self._clock = max_turns, ttl, max_sessions, clock
        self._data: OrderedDict[str, tuple[float, deque]] = OrderedDict()   # 세션 → (마지막 사용 시각, 턴들)
        self._lock = threading.Lock()

    def _expire(self, now: float) -> None:
        for sid in [s for s, (t, _) in self._data.items() if now - t > self.ttl]:
            del self._data[sid]

    def get(self, session_id: str | None) -> list[tuple[str, str]]:
        if not session_id:
            return []
        with self._lock:
            self._expire(self._clock())
            item = self._data.get(session_id)
            return list(item[1]) if item else []

    def add(self, session_id: str | None, question: str, answer: str) -> None:
        if not session_id:
            return
        with self._lock:
            now = self._clock()
            self._expire(now)
            turns = self._data.get(session_id, (now, deque(maxlen=self.max_turns)))[1]
            turns.append((question, answer[:ANSWER_CHARS]))
            self._data[session_id] = (now, turns)
            self._data.move_to_end(session_id)
            while len(self._data) > self.max_sessions:
                self._data.popitem(last=False)
