"""학습 가이드 저장: 한 사람용 학습 목적·관심사(`study_profile`)와 확인 기록(`study_checks`, 추가만).
게시글 note나 RAG 색인과 분리해 확인 기록이 노트 근거로 다시 쓰이지 않게 한다."""
from .posts_store import _iso, _now, _object_id


class StudyStore:
    def __init__(self, db):
        self._profile, self._checks = db["study_profile"], db["study_checks"]
        self._quiz_cursor = db["study_quiz_cursor"]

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

    def list_checks(self, goal):
        """상태 계산용: 그 목적의 기록에서 post_id·goal·verdict·created_at과, 있으면 note_version.
        note_version이 없는 이전 기록만 상태 계산에서 시각 비교로 떨어진다."""
        docs = self._checks.find({"goal": goal}, {"post_id": 1, "goal": 1, "verdict": 1, "created_at": 1, "note_version": 1})
        return [{"post_id": d["post_id"], "goal": d["goal"], "verdict": d["verdict"], "created_at": _iso(d["created_at"]),
                 **({"note_version": d["note_version"]} if d.get("note_version") else {})}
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
