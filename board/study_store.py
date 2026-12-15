"""학습 가이드 저장: 한 사람용 학습 목적·관심사(`study_profile`)와 확인 기록(`study_checks`, 같은 질문은 최신 1건 갱신).
게시글 note나 RAG 색인과 분리해 확인 기록이 노트 근거로 다시 쓰이지 않게 한다."""
from .posts_store import _iso, _now, _object_id
from .study import question_key


class StudyStore:
    def __init__(self, db):
        self._profile, self._checks = db["study_profile"], db["study_checks"]
        self._quiz_cursor = db["study_quiz_cursor"]
        # 새 퀴즈로 발급한 질문(미응답 포함). 노트·정규화 질문마다 하나: 같은 질문을 다시 내지 않는 원자적 예약.
        self._issued, self._issued_ready = db["study_quiz_questions"], False

    def get_goal(self):
        doc = self._profile.find_one({"_id": "default"})
        return (doc or {}).get("goal")  # 관심사만 저장된 문서에는 goal이 없다

    def set_goal(self, goal):
        self._profile.update_one({"_id": "default"}, {"$set": {"goal": goal, "updated_at": _now()}}, upsert=True)
        return goal

    def get_interests(self):
        doc = self._profile.find_one({"_id": "default"}, {"interests": 1})
        return (doc or {}).get("interests", [])

    def set_interests(self, interests):
        # goal과 다른 필드만 덮어써 목적·관심사 저장이 서로 지우지 않는다.
        self._profile.update_one({"_id": "default"}, {"$set": {"interests": interests, "updated_at": _now()}}, upsert=True)
        return interests

    def next_quiz_offset(self, post_id, goal, version):
        """동일 노트·목적·버전의 다음 세션을 순환(원자적 증가)."""
        from pymongo import ReturnDocument
        doc = self._quiz_cursor.find_one_and_update(
            {"_id": f"quiz:{post_id}:{goal}:{version}"}, {"$inc": {"offset": 1}},
            upsert=True, return_document=ReturnDocument.BEFORE)
        return doc["offset"] if doc else 0

    def asked_questions(self, post_id):
        """이 노트에서 이미 낸 질문(최근 것부터): 발급 기록 + 목적·버전과 무관한 모든 답변 기록(발급 기록 이전 데이터 포함)."""
        issued = [(d["created_at"], d["question"]) for d in self._issued.find({"post_id": post_id}, {"question": 1, "created_at": 1})]
        answered = [(d["created_at"], d["question"]) for d in self._checks.find({"post_id": post_id}, {"question": 1, "created_at": 1})
                    if isinstance(d.get("question"), str)]
        return list(dict.fromkeys(q for _, q in sorted(issued + answered, key=lambda x: x[0], reverse=True)))

    def reserve_question(self, post_id, question, meta):
        """새 퀴즈 질문 예약. 같은 노트에 정규화가 같은 질문이 이미 있으면 None(고유 인덱스라 동시 요청도 하나만 성공)."""
        from pymongo.errors import DuplicateKeyError
        if not self._issued_ready:
            self._issued.create_index([("post_id", 1), ("key", 1)], unique=True)
            self._issued_ready = True
        try:
            return self._issued.insert_one({"post_id": post_id, "key": question_key(question), "question": question,
                                            **meta, "created_at": _now()}).inserted_id
        except DuplicateKeyError:
            return None

    def release_questions(self, ids):
        """이번 요청에서 예약했지만 사용자에게 돌려주지 못한 질문(LLM 실패)만 푼다. 답변 기록은 건드리지 않는다."""
        if ids:
            self._issued.delete_many({"_id": {"$in": list(ids)}})

    def list_checks(self, goal):
        """상태·점수 계산용: 그 목적의 기록에서 post_id·goal·verdict·created_at·question과, 있으면 note_version·section_index.
        note_version이 없는 이전 기록만 상태 계산에서 시각 비교로 떨어진다."""
        docs = self._checks.find({"goal": goal}, {"post_id": 1, "goal": 1, "verdict": 1, "created_at": 1, "note_version": 1,
                                                  "question": 1, "section_index": 1})
        return [{"post_id": d["post_id"], "goal": d["goal"], "verdict": d["verdict"], "created_at": _iso(d["created_at"]),
                 "question": d.get("question"), **({"note_version": d["note_version"]} if d.get("note_version") else {}),
                 **({"section_index": d["section_index"]} if "section_index" in d else {})}
                for d in docs.sort([("created_at", 1), ("_id", 1)])]

    def recent_checks(self, goal, post_id, limit=5):
        """개념 상세용: 그 목적·노트의 기록 최신순 limit개(0이면 전부. 질문·답·판단·피드백·시각, 있으면 note_version)."""
        docs = self._checks.find({"goal": goal, "post_id": post_id}, {"question": 1, "answer": 1, "verdict": 1,
                                                                     "feedback": 1, "created_at": 1, "note_version": 1,
                                                                     "section_index": 1, "section_total": 1, "section_title": 1})
        return [{**d, "_id": str(d["_id"]), "created_at": _iso(d["created_at"])}
                for d in docs.sort([("created_at", -1), ("_id", -1)]).limit(limit)]

    def get_check(self, check_id, goal, post_id):
        """재응답용: 그 목적·노트의 기록 한 건(질문·note_version·구간 번호). 없거나 다른 노트·목적이면 None."""
        oid = _object_id(check_id)
        return oid and self._checks.find_one({"_id": oid, "goal": goal, "post_id": post_id},
                                             {"_id": 0, "question": 1, "note_version": 1, "section_index": 1})

    def add_check(self, fields):
        doc = {**fields, "created_at": _now()}
        self._checks.insert_one(doc)
        return _iso(doc["created_at"])

    def save_check(self, fields):
        """답변 저장: 같은 (노트, 목적, 노트 버전, 구간, 질문)의 가장 최근 기록이 있으면 그 답·판단·피드백·시각만 고치고,
        없으면 새로 넣는다. 그보다 오래된 중복 기록(이전 방식으로 쌓인 시도)은 건드리지 않는다.
        shortcut: 기존 중복 때문에 고유 인덱스를 걸 수 없어 첫 제출이 동시에 두 번 오면 두 건이 생길 수 있다,
        점수·화면은 질문별 최신 1건만 쓰므로(+10 한 번) 결과는 같다."""
        from pymongo import ReturnDocument
        key = {k: fields[k] for k in ("post_id", "goal", "note_version", "question")}
        key["section_index"] = fields["section_index"] if "section_index" in fields else {"$exists": False}
        now = _now()
        doc = self._checks.find_one_and_update(
            key, {"$set": {**{k: v for k, v in fields.items() if k not in key}, "created_at": now}},
            sort=[("created_at", -1), ("_id", -1)], return_document=ReturnDocument.AFTER)
        if doc is None:
            return self.add_check(fields)
        return _iso(now)
