"""Multi-role worker entrypoint: deploy the same monolith codebase as dedicated worker processes.

Usage:
  python -m app.workers.runner --role generation
  python -m app.workers.runner --role publish
  python -m app.workers.runner --role data
  python -m app.workers.runner --role scheduler
  python -m app.workers.runner --role all
"""

from __future__ import annotations

import argparse
import logging
import signal
import time
import uuid

from app.core.database import SessionLocal
from app.services.job_queue import run_worker_once
from app.services.scheduler import run_scheduler_tick

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("threads.worker")

ROLE_JOB_TYPES: dict[str, tuple[str, ...]] = {
    "generation": ("generation", "generation_variants"),
    "publish": ("publish",),
    "data": ("insights_collect", "comments_sync", "daily_followers"),
    "all": ("generation", "generation_variants", "publish", "insights_collect", "comments_sync", "daily_followers"),
}


def run_loop(*, role: str, poll_interval: float = 2.0, scheduler_interval: float = 30.0) -> None:
    stop = False

    def _handle_stop(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    worker_id = f"{role}-{uuid.uuid4().hex[:8]}"
    job_types = ROLE_JOB_TYPES.get(role)
    last_sched_at = 0.0
    logger.info("Starting Threads worker '%s' (role=%s)", worker_id, role)

    while not stop:
        did_work = False
        db = SessionLocal()
        try:
            if role in {"scheduler", "all"} and (time.monotonic() - last_sched_at) >= scheduler_interval:
                summary = run_scheduler_tick(db)
                last_sched_at = time.monotonic()
                logger.info("Scheduler tick: %s", summary)

            if job_types:
                job = run_worker_once(db, worker_id=worker_id, job_types=job_types)
                if job is not None:
                    did_work = True
                    logger.info("Processed job %s (%s) -> %s", job.id, job.job_type, job.status)
        except Exception:
            logger.exception("Worker loop error in %s", worker_id)
        finally:
            db.close()

        if not did_work:
            time.sleep(poll_interval)

    logger.info("Worker '%s' stopped cleanly", worker_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Threads Content Core multi-role worker runner")
    parser.add_argument(
        "--role",
        choices=("generation", "publish", "data", "scheduler", "all"),
        default="all",
    )
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--scheduler-interval", type=float, default=30.0)
    args = parser.parse_args()
    run_loop(role=args.role, poll_interval=args.poll_interval, scheduler_interval=args.scheduler_interval)


if __name__ == "__main__":
    main()
