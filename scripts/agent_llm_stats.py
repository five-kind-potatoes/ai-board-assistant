"""Agent LLM 호출 기록(agent_llm_calls) 최근 분포를 읽기 전용으로 출력한다.

실행: .venv/bin/python scripts/agent_llm_stats.py [시간 범위(기본 24)]
.env의 MONGO_URI·MONGO_DB_NAME을 쓰고, 쓰기는 하지 않는다. 오래된 기록 정리는 프로토타입이라 하지 않는다.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def summarize(collection, since):
    """since 이후 시도를 (결과, 오류 분류, HTTP 상태)별로 센다. 많은 것부터."""
    rows = collection.aggregate([
        {"$match": {"at": {"$gte": since}}},
        {"$group": {"_id": {"result": "$result", "error_type": "$error_type", "http_status": "$http_status"},
                    "count": {"$sum": 1}, "avg_ms": {"$avg": "$duration_ms"}, "runs": {"$addToSet": "$run_id"}}},
        {"$sort": {"count": -1}}])
    return [{**r["_id"], "count": r["count"], "avg_ms": round(r["avg_ms"] or 0), "runs": len(r["runs"])} for r in rows]


def main():
    import os
    from dotenv import load_dotenv
    from pymongo import MongoClient

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 24
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    client = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017"), tz_aware=True, serverSelectionTimeoutMS=3000)
    try:
        calls = client[os.environ.get("MONGO_DB_NAME", "ai_board")]["agent_llm_calls"]
        rows = summarize(calls, since)
        total = sum(r["count"] for r in rows)
        print(f"최근 {hours:g}시간 Agent LLM 호출 시도 {total}건")
        for r in rows:
            label = "ok" if r["result"] == "ok" else f"error {r['error_type']}"
            print(f"  {label:<20} {r['count']:>4}건  실행 {r['runs']:>3}개  평균 {r['avg_ms']}ms")
    finally:
        client.close()


if __name__ == "__main__":
    main()
