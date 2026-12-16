"""30분마다 수집 1회(collector.run.run_once)를 실행하는 상주 프로세스.

docker compose의 `collector` 서비스가 이 파일을 실행합니다 (`python -m collector.scheduler`).
웹 서버(Flask)와 다른 컨테이너에서 도는 이유:
  - Flask --debug는 코드가 바뀌면 프로세스를 재시작하고, 감시용 프로세스까지 2개가 떠서
    스케줄러를 웹 안에 넣으면 수집이 두 번 돌 수 있습니다.
  - 수집이 느리거나 실패해도 웹 화면은 영향을 받지 않습니다.

한 회차 = RSS 수집 → 저장 → 호재/악재 분류 → Chroma 색인 (collector/run.py).
"""
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler

from collector.run import run_once, setup_logging

logger = logging.getLogger("collector.scheduler")
KST = ZoneInfo("Asia/Seoul")


def interval_minutes() -> int:
    """수집 간격(분). 기본 30. 너무 짧게 잡으면 RSS 사이트와 Gemini 무료 한도에 부담이 되므로 최소 10분."""
    return max(10, int(os.getenv("COLLECT_INTERVAL_MINUTES", "30")))


def collect_job(run=run_once) -> None:
    """회차 하나. 어떤 오류가 나도 스케줄러는 죽지 않고 다음 회차를 기다립니다."""
    try:
        report = run()
        logger.info("회차 끝: %s", report.summary())
    except Exception:
        logger.exception("회차 실패 (다음 회차에 다시 시도)")


def build_scheduler(run=run_once, start_now: bool = True) -> BlockingScheduler:
    sched = BlockingScheduler(timezone=KST)
    sched.add_job(
        collect_job, "interval", args=[run], minutes=interval_minutes(), id="collect",
        next_run_time=datetime.now(KST) if start_now else None,  # 컨테이너가 뜨자마자 한 번 실행
        max_instances=1,         # 앞 회차가 30분 넘게 걸려도 겹쳐 돌지 않게 (SQLite 쓰기 충돌 방지)
        coalesce=True,           # PC가 잠들었다 깨서 밀린 회차가 여러 개여도 한 번만 실행
        misfire_grace_time=600,  # 10분까지 늦은 회차는 실행, 그보다 늦으면 건너뛰고 다음 회차
    )
    return sched


def main() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    setup_logging()

    from app import create_app
    create_app()                                     # DB 연결 + 테이블/새 컬럼 준비

    start_now = os.getenv("COLLECT_RUN_ON_START", "1") != "0"
    logger.info("수집 스케줄러 시작: %d분 간격, 시작 즉시 실행=%s", interval_minutes(), start_now)
    build_scheduler(start_now=start_now).start()     # Ctrl+C 또는 docker compose stop까지 계속


if __name__ == "__main__":
    main()
