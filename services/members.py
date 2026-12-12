"""팀원 규칙. 이름이 바뀌거나 팀원이 지워지면 그 사람이 쓴 글·댓글의 RAG 조각을 고쳐요."""
from repositories import members as members_repo
from services import rag


def update_member(oid, fields):
    """고쳤으면 True, 그런 팀원이 없으면 False. 이름이 같으면 이미 있는 이름 오류를 내요."""
    before = members_repo.get(oid)
    found = members_repo.update(oid, fields)
    if found and before and before["name"] != fields.get("name"):
        rag.sync_member(oid)
    return found


def delete_member(oid):
    """지웠으면 True, 그런 팀원이 없으면 False. 글과 댓글은 남고, 조각의 작성자는 '지금은 없는 팀원'이 돼요."""
    deleted = members_repo.delete(oid)
    if deleted:
        rag.sync_member(oid)
    return deleted
