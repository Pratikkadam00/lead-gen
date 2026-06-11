from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _load_local_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    env_path = PROJECT_ROOT / ".env"
    if env_path.exists():
        load_dotenv(env_path, override=False)


_load_local_env()

from app.core.config import BRAVE_SEARCH_COST_PER_REQUEST
from app.core.database import get_connection, init_db
from app.core.security_guard import SecurityGuard
from app.services.overnight_scheduler_service import OvernightSessionProfile, run_overnight_session


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run one bounded overnight scheduler session, then exit.",
    )
    parser.add_argument("--run-id", type=int, default=None, help="Optional existing run to resume.")
    parser.add_argument("--target-records", type=int, default=100)
    parser.add_argument("--runtime-minutes", type=float, default=180)
    parser.add_argument("--max-tasks", type=int, default=300)
    parser.add_argument("--max-items", type=int, default=2000)
    parser.add_argument("--max-provider-requests", type=int, default=50)
    parser.add_argument("--max-failures", type=int, default=10)
    parser.add_argument("--start-time", default="22:00")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    profile = OvernightSessionProfile(
        start_time=args.start_time,
        target_record_count=args.target_records,
        max_runtime_minutes_per_session=args.runtime_minutes,
        max_tasks_per_session=args.max_tasks,
        max_records_processed_per_session=args.max_items,
        max_consecutive_failures=args.max_failures,
        max_provider_requests_per_session=args.max_provider_requests,
    )
    estimated_cost = profile.safe_task_limit() * float(BRAVE_SEARCH_COST_PER_REQUEST)
    print("OVERNIGHT SCHEDULER SESSION")
    print(f"Mode: one bounded session, then exit")
    print(f"Target records: {profile.target_record_count}")
    print(f"Max runtime minutes: {profile.max_runtime_minutes_per_session}")
    print(f"Max tasks this session: {profile.safe_task_limit()}")
    print(f"Max items this session: {profile.max_records_processed_per_session}")
    print(f"Estimated provider cost ceiling: ${estimated_cost:.2f}")
    print("No outreach is sent. Existing budgets, checkpoints, queue memory, and fresh-only export rules remain active.")

    conn = get_connection()
    init_db(conn)
    guard = SecurityGuard(conn)
    try:
        result = run_overnight_session(
            guard,
            selected_run_id=args.run_id,
            profile=profile,
            confirmed=True,
        )
        report = result.get("yield_report") or {}
        paths = result.get("yield_report_paths") or {}
        print("")
        print("OVERNIGHT SESSION REPORT")
        print(f"Status: {result.get('status')}")
        print(f"Run ID: {result.get('run_id')}")
        print(f"Tasks completed: {report.get('tasks_completed', 0)}")
        print(f"Items reviewed: {report.get('total_items_reviewed', 0)}")
        print(f"Export-ready records: {report.get('export_ready_records', 0)}")
        print(f"Duplicates skipped: {report.get('duplicates_skipped', 0)}")
        print(f"Failures/timeouts: {report.get('timeout_failure_count', 0)}")
        print(f"Recommended next action: {report.get('recommended_next_action', '')}")
        print(f"Yield CSV: {paths.get('csv', '')}")
        print(f"Yield MD: {paths.get('md', '')}")
        return 0 if result.get("status") not in {"failed", "failure_limit_reached"} else 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
