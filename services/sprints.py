"""스프린트 규칙: 만들기, 고치기, 삭제, 팀 회고, Try 실천 체크. 저장한 뒤 RAG 조각도 맞춰요."""
from repositories import posts as posts_repo
from repositories import sprints as sprints_repo
from services import rag


class TryChangedError(Exception):
    """체크하려는 Try가 그사이 바뀌었을 때 (누가 회고를 고친 경우)."""


def create_sprint(fields):
    sprint = sprints_repo.create(fields)
    rag.sync_sprint(sprint["_id"])
    return sprint


def update_sprint(sprint, fields):
    sprints_repo.update(sprint["_id"], fields)
    # 기간이 바뀌면 연결된 회고 글 조각의 "스프린트 기간"도 바뀌어요
    period_changed = (fields["start_date"], fields["end_date"]) != (sprint["start_date"], sprint["end_date"])
    rag.sync_sprint(sprint["_id"], with_posts=period_changed)


def delete_sprint(sprint):
    """스프린트를 지우면 연결된 글들은 남기고 연결만 풀어요."""
    linked = [p["_id"] for p in posts_repo.list_by_sprint(sprint["_id"])]
    posts_repo.unlink_sprint(sprint["_id"])
    sprints_repo.delete(sprint["_id"])
    rag.remove_sprint(sprint["_id"], unlinked_post_oids=linked)


def save_retro(sprint, keep, problem, try_texts):
    """팀 회고를 저장해요. 내용이 같은 Try는 실천 체크를 그대로 이어받아요."""
    old_done = {t["text"]: t.get("done") for t in sprint.get("tries", [])}
    tries = [{"text": text, "done": old_done.get(text)} for text in try_texts]
    sprints_repo.set_retro(sprint["_id"], keep, problem, tries)
    rag.sync_sprint(sprint["_id"])


def check_try(sprint, index, text, done):
    """index번째 Try의 실천 여부를 저장해요.
    그사이 회고가 바뀌어 번호가 다른 Try를 가리키면 TryChangedError를 내요.
    실천 여부는 조각에 넣지 않아서 RAG 조각은 그대로 둬요."""
    tries = sprint.get("tries", [])
    if not 0 <= index < len(tries) or tries[index]["text"] != text:
        raise TryChangedError
    sprints_repo.set_try_done(sprint["_id"], index, done)
