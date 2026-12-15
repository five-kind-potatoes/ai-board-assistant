"""MCP tool의 내용: 감자밭 기능을 AI가 부를 수 있는 일 단위로 묶어요.

mcp_server.py는 여기 함수들을 tool로 등록하기만 해요. 화면(routes/)과 같은 repositories/를 불러 써요.

- "나"는 서버를 켤 때 환경 변수 POTATO_MEMBER(팀원 이름)로 정해요. tool 입력으로 팀원을 받지 않아서
  남의 할 일은 보거나 고칠 수 없어요.
- 결과는 JSON으로 보낼 수 있는 dict로 돌려줘요 (ObjectId, datetime 없이).
- 8-1에서는 정상 입력만 생각해요. 검증, 오류 응답, 호출 로그는 8-2에서 더해요.
"""
import os
from datetime import date

from repositories import members as members_repo
from repositories import records as records_repo
from repositories import sprints as sprints_repo

MEMBER_ENV = "POTATO_MEMBER"


def _me():
    """POTATO_MEMBER로 정한 팀원 문서."""
    return members_repo.find_by_name(os.getenv(MEMBER_ENV, "").strip())


def _member_name(member_oid):
    member = members_repo.get(member_oid)
    return member["name"] if member else "(지금은 없는 팀원)"


# ---------- 할 일 ----------

def get_my_todos(date_str=None):
    """내 할 일 목록. date_str이 없으면 오늘. 번호는 1부터 매겨요."""
    me = _me()
    day = date_str or date.today().isoformat()
    record = records_repo.get(me["_id"], day)
    todos = (record or {}).get("todos", [])
    return {
        "member": me["name"],
        "date": day,
        "todos": [{"number": i, "text": t["text"], "done": t["done"]} for i, t in enumerate(todos, 1)],
        "done_count": sum(1 for t in todos if t["done"]),
        "total": len(todos),
    }


# ---------- 스프린트 ----------

def get_current_sprint():
    """오늘이 들어 있는 스프린트와, 그 앞 스프린트 팀 회고에서 정한 Try."""
    sprint = sprints_repo.current()
    if sprint is None:
        return {"found": False, "message": "오늘 날짜에 진행 중인 스프린트가 없어요."}

    prev = sprints_repo.previous(sprint)
    return {
        "found": True,
        "number": sprint["number"],
        "start_date": sprint["start_date"],
        "end_date": sprint["end_date"],
        "goal": sprint.get("goal", ""),
        "note": sprint.get("note", ""),
        "roles": [{"member": _member_name(r["member_id"]), "role": r["role"]}
                  for r in sprint.get("roles", [])],
        # 지난 스프린트 회고에서 "다음에 해 볼 것"으로 정한 것들. done이 None이면 아직 해 봤는지 안 적었어요
        "tries_from_previous": [{"text": t["text"], "done": t.get("done")}
                                for t in (prev or {}).get("tries", [])],
    }
