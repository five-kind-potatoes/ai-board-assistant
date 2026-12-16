"""실제 Gemini + MCP로 Agent를 돌려 보고 결과를 파일로 남기는 스크립트 (README "테스트 질문 5개와 실행 결과"용).

    docker compose exec web python -m agent.try_agent            # 전체 (README 5문항 + AI로 점검 + 추가 2문항)
    docker compose exec web python -m agent.try_agent --only 2   # 2번만

결과: docs/tests/agent/real_run.json (질문, 유형, 사용 tool, 답변, 중단 이유, 걸린 시간)
실행 과정 로그는 평소처럼 logs/agent_runs.jsonl, MCP 호출은 logs/mcp_tools.jsonl 에도 남습니다.

무료 한도: 질문 1개 = Gemini 2~5번. 분당 한도에 걸리지 않도록 질문 사이에 --pause초(기본 20초) 쉽니다.
"""
import argparse
import json
import sys
import time
from pathlib import Path

OUT = Path("docs/tests/agent/real_run.json")

# 상세 화면 질문은 댓글이 가장 많은 글로 (post_id는 실행할 때 DB에서 고름)
CASES = [
    {"no": 1, "readme": True, "label": "게시판 질문 답변", "payload": {"question": "ETF 자금 유입 관련 뉴스 알려줘"}},
    {"no": 2, "readme": True, "label": "시세 질문", "payload": {"question": "BTC랑 ETH 지금 얼마야?"}},
    {"no": 3, "readme": True, "label": "주간 리포트",
     "payload": {"question": "이번 주 호재/악재 비율이랑 많이 나온 코인 알려줘"}},
    {"no": 4, "readme": True, "label": "댓글 요약 (상세 화면)", "post": "most_comments",
     "payload": {"question": "이 글 댓글 흐름 정리해줘"}},
    {"no": 5, "readme": True, "label": "중복 글 확인",
     "payload": {"question": "비트코인 현물 ETF에 자금이 계속 들어온다는 내용으로 새 글을 쓰려는데 비슷한 글이 이미 있어?"}},
    {"no": 6, "readme": False, "label": "AI로 점검 (통합 시나리오)",
     "payload": {"mode": "check_draft", "draft": {
         "title": "ETF 유입 계속되면 BTC 버틸까?",
         "body": "ETF 유입이 계속돼서 BTC가 1억 4천만 원 위에서 버틸 것 같습니다. 올려도 될까요?"}}},
    {"no": 7, "readme": False, "label": "운영자 보조 (상세 화면)", "post": "most_comments",
     "payload": {"question": "이 글 댓글 중에 과열되거나 논쟁이 심한 게 있어?"}},
    {"no": 8, "readme": False, "label": "범위 밖", "payload": {"question": "오늘 점심 뭐 먹을까?"}},
]


def most_commented_post_id() -> int | None:
    from sqlalchemy import func, select

    from db.models import Comment
    from db.session import SessionLocal
    with SessionLocal() as s:
        row = s.execute(select(Comment.post_id, func.count()).group_by(Comment.post_id)
                        .order_by(func.count().desc()).limit(1)).first()
    if row:
        return row[0]
    # 수집 뉴스에는 댓글이 없을 수 있음 → 가장 최근 글 (Agent가 "댓글 없음"이라고 답해야 정상)
    from db.models import Post
    with SessionLocal() as s:
        return s.scalar(select(Post.id).order_by(Post.created_at.desc()).limit(1))


def run_cases(svc, cases, pause: float, sleep=time.sleep) -> list[dict]:
    results = []
    for i, case in enumerate(cases):
        if i:
            sleep(pause)
        payload = dict(case["payload"])
        if case.get("post"):
            payload["post_id"] = most_commented_post_id()
        started = time.perf_counter()
        try:
            r = svc.run(payload)
        except Exception as e:                      # 입력 오류, 한도, MCP 꺼짐도 결과로 남김
            r = {"status": "error", "reason": type(e).__name__, "answer": str(e), "used_tools": []}
        r["wall_ms"] = int((time.perf_counter() - started) * 1000)
        results.append({"no": case["no"], "label": case["label"], "readme": case["readme"], "request": payload, "result": r})
        mark = "OK " if r.get("status") == "ok" else "STOP"
        print(f"[{mark}] {case['no']}. {case['label']} | 유형={r.get('request_type')} | tool={r.get('used_tools')} "
              f"| 이유={r.get('reason')} | {r['wall_ms']}ms\n      {str(r.get('answer'))[:200]}\n")
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="실제 Gemini로 Agent 질문들을 실행하고 결과를 저장합니다.")
    parser.add_argument("--only", type=int, action="append", help="이 번호만 (여러 번 줄 수 있음)")
    parser.add_argument("--pause", type=float, default=20.0, help="질문 사이 쉬는 시간(초)")
    opts = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")      # 윈도우 터미널 한글 깨짐 방지

    from app import create_app
    from app.routes import api
    app = create_app()
    cases = [c for c in CASES if not opts.only or c["no"] in opts.only]
    with app.app_context():
        svc = api._agent_service()
        svc.limit = 0                                 # 스크립트는 pause로 속도를 조절하므로 분당 제한 끔
        results = run_cases(svc, cases, opts.pause)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
