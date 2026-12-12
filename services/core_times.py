"""코어타임 규칙. 저장한 뒤 RAG 조각도 맞춰요."""
from repositories import core_times as core_times_repo
from services import rag


def save_core_time(date_str, fields, member_oid):
    """그날 코어타임이 없으면 만들고, 있으면 고쳐요."""
    core_times_repo.upsert(date_str, fields, member_oid)
    rag.sync_core_time(date_str)
