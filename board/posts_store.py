"""MongoDB `posts` 컬렉션 조회·변경과 API 응답 형태로의 직렬화."""
import re
from datetime import date, datetime, time, timedelta, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument

from .rendering import render_markdown


def _now():
    # MongoDB는 밀리초까지 저장하므로 응답 값과 저장 값을 맞춘다.
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _object_id(post_id):
    try:
        return ObjectId(post_id)
    except (InvalidId, TypeError):
        return None


def _comment_out(c):
    # ID가 없는 기존 note는 flask note-ids로 ID를 붙이기 전까지 id가 null이다.
    return {"id": c.get("id"), "author": c["author"], "body": c["body"], "body_html": render_markdown(c["body"]),
            "created_at": _iso(c["created_at"]),
            "updated_at": _iso(c["updated_at"]) if c.get("updated_at") else None}


def _summary_out(doc):
    return {
        "id": str(doc["_id"]),
        "title": doc["title"],
        "author": doc["author"],
        "tags": doc.get("tags", []),
        "created_at": _iso(doc["created_at"]),
        "comment_count": len(doc.get("comments", [])),
    }


def _detail_out(doc):
    out = _summary_out(doc)
    out["updated_at"] = _iso(doc["updated_at"]) if doc.get("updated_at") else None
    out["body"] = doc["body"]
    out["body_html"] = render_markdown(doc["body"])
    out["comments"] = [_comment_out(c) for c in doc.get("comments", [])]
    if doc.get("section_meta"):
        out["section_meta"] = doc["section_meta"]  # AI 구간 제목·note 분류(sections.py). 없으면 기존 글처럼 '본문'
    return out


KST = timezone(timedelta(hours=9))  # 검색 기간의 날짜 기준(사용자 지역). 저장 시각은 UTC다.
EXCERPT = 200


def _excerpt(doc, q):
    """키워드가 처음 나온 본문(없으면 Sticky Memo) 주변 200자, 키워드가 없거나 제목에만 있으면 본문 앞 200자."""
    texts = [doc.get("body", "")] + [c.get("body", "") for c in doc.get("comments", [])]
    for text in texts if q else []:
        at = text.lower().find(q.lower())
        if at >= 0:
            start = max(0, at - EXCERPT // 3)
            return text[start:start + EXCERPT]
    return texts[0][:EXCERPT]


class PostStore:
    """없는 글이나 잘못된 ID는 None/False로 돌려준다. 입력 검증은 호출하는 쪽 책임이다."""

    def __init__(self, collection):
        self._collection = collection

    def list_tags(self):
        """현재 저장된 글의 고유 태그. 별도의 태그 레코드는 만들지 않는다."""
        return sorted(set(self._collection.distinct("tags")))

    def list_summaries(self):
        # shortcut: 페이지네이션 없음, 게시글이 수백 개를 넘으면 limit/skip 추가
        docs = self._collection.find({}, {"body": 0}).sort([("created_at", -1), ("_id", -1)])
        return [_summary_out(d) for d in docs]

    def search(self, q=None, tags=(), start=None, end=None, limit=20):
        """키워드(제목·본문·Sticky Memo, 대소문자 무시, 글자 그대로)·Page Flags(모두 포함)·KST 날짜 기간(양끝 포함)으로 거른
        (전체 수, 최신순 limit개 요약+발췌)."""
        query = {}
        if q:
            pattern = {"$regex": re.escape(q), "$options": "i"}
            query["$or"] = [{"title": pattern}, {"body": pattern}, {"comments.body": pattern}]
        if tags:
            query["tags"] = {"$all": list(tags)}
        # 표현 가능한 첫·마지막 날짜는 그쪽 끝을 열어 둔다(다음 날·UTC 변환이 datetime 범위를 넘는다). 결과는 같다.
        start = start if start and start > date.min else None
        end = end if end and end < date.max else None
        if start or end:
            query["created_at"] = {}
            if start:
                query["created_at"]["$gte"] = datetime.combine(start, time(), KST)
            if end:
                query["created_at"]["$lt"] = datetime.combine(end + timedelta(days=1), time(), KST)
        total = self._collection.count_documents(query)
        docs = self._collection.find(query).sort([("created_at", -1), ("_id", -1)]).limit(limit)
        return total, [{**_summary_out(d), "excerpt": _excerpt(d, q)} for d in docs]

    def list_for_index(self):
        """RAG 재색인용 전체 글: 색인에 쓰는 필드(제목·본문·태그·댓글 작성자·내용)만."""
        docs = self._collection.find({}, {"title": 1, "body": 1, "tags": 1, "comments.id": 1, "comments.author": 1,
                                          "comments.body": 1, "section_meta": 1})
        return [{"id": str(d["_id"]), "title": d["title"], "body": d["body"], "tags": d.get("tags", []),
                 "comments": d.get("comments", []), **({"section_meta": d["section_meta"]} if d.get("section_meta") else {})}
                for d in docs]

    def list_for_study(self):
        """학습 상태 계산용: 노트 버전·퀴즈 가능 여부도 본문에서 계산한다."""
        docs = self._collection.find({}, {"title": 1, "body": 1, "tags": 1, "created_at": 1, "updated_at": 1, "section_meta": 1})
        return [{"id": str(d["_id"]), "title": d["title"], "body": d["body"], "tags": d.get("tags", []),
                 "section_meta": d.get("section_meta"),
                 "created_at": _iso(d["created_at"]),
                 "updated_at": _iso(d["updated_at"]) if d.get("updated_at") else None} for d in docs]

    def get_topic(self, post_id):
        """상세 질문의 모호성 해소 힌트: 제목·태그만 읽는다(본문·note는 읽지 않는다). 없거나 잘못된 ID면 None."""
        oid = _object_id(post_id)
        doc = oid and self._collection.find_one({"_id": oid}, {"_id": 0, "title": 1, "tags": 1})
        return {"title": doc["title"], "tags": doc.get("tags") or []} if doc else None

    def get(self, post_id):
        oid = _object_id(post_id)
        doc = oid and self._collection.find_one({"_id": oid})
        return _detail_out(doc) if doc else None

    def create(self, fields):
        doc = {**fields, "created_at": _now(), "comments": []}
        doc["_id"] = self._collection.insert_one(doc).inserted_id
        return _detail_out(doc)

    def update(self, post_id, fields):
        """받은 필드(제목·본문·태그, 준 경우 작성자)만 바꾼다. ID·created_at·comments는 그대로 둔다."""
        oid = _object_id(post_id)
        doc = oid and self._collection.find_one_and_update(
            {"_id": oid}, {"$set": {**fields, "updated_at": _now()}}, return_document=ReturnDocument.AFTER)
        return _detail_out(doc) if doc else None

    def delete(self, post_id):
        oid = _object_id(post_id)
        return bool(oid) and self._collection.delete_one({"_id": oid}).deleted_count == 1

    def add_comment(self, post_id, fields):
        oid = _object_id(post_id)
        comment = {"id": str(ObjectId()), **fields, "created_at": _now()}
        if not oid or self._collection.update_one({"_id": oid}, {"$push": {"comments": comment}}).matched_count == 0:
            return None
        return _comment_out(comment)

    def update_comment(self, post_id, comment_id, fields):
        """note 내용만 바꾸고 수정 시각을 남긴다. 작성자·작성 시각·ID는 그대로 둔다."""
        oid = _object_id(post_id)
        doc = oid and self._collection.find_one_and_update(
            {"_id": oid, "comments.id": comment_id},
            {"$set": {f"comments.$.{k}": v for k, v in {**fields, "updated_at": _now()}.items()}},
            projection={"comments": {"$elemMatch": {"id": comment_id}}}, return_document=ReturnDocument.AFTER)
        return _comment_out(doc["comments"][0]) if doc else None

    def delete_comment(self, post_id, comment_id):
        oid = _object_id(post_id)
        return bool(oid) and self._collection.update_one(
            {"_id": oid, "comments.id": comment_id}, {"$pull": {"comments": {"id": comment_id}}}).modified_count == 1

    def add_missing_comment_ids(self):
        """ID 없는 기존 note에 ID를 붙인다. 이미 ID가 있는 note와 다른 필드는 건드리지 않으므로 다시 실행해도 결과가 같다.

        읽은 뒤 note 배열이 바뀐 글은 덮어쓰지 않고 건너뛴다(다시 실행하면 처리된다). (글 수, note 수, 건너뛴 글 수)를 돌려준다.
        """
        posts = notes = skipped = 0
        for doc in self._collection.find({"comments": {"$elemMatch": {"id": {"$exists": False}}}}, {"comments": 1}):
            added = sum("id" not in c for c in doc["comments"])
            comments = [c if "id" in c else {"id": str(ObjectId()), **c} for c in doc["comments"]]
            if self._collection.update_one({"_id": doc["_id"], "comments": doc["comments"]},
                                           {"$set": {"comments": comments}}).modified_count:
                posts, notes = posts + 1, notes + added
            else:
                skipped += 1
        return posts, notes, skipped
