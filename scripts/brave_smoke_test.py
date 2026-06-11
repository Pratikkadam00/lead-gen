from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.database import get_api_usage_summary, get_connection, init_db
from app.services.brave_search_service import BraveSearchService


def main() -> None:
    conn = get_connection()
    init_db(conn)
    service = BraveSearchService(conn)
    if not service.is_enabled():
        print("Brave smoke test skipped: BRAVE_SEARCH_ENABLED=true and BRAVE_SEARCH_API_KEY are required in .env.")
        return
    before = get_api_usage_summary(conn, provider="brave")["requests_used_today"]
    results = service.search(
        "luxury real estate developer Dubai official website",
        count=5,
        country="AE",
        request_type="live_smoke_test",
        respect_query_memory=False,
        max_retries=0,
    )
    after_summary = get_api_usage_summary(conn, provider="brave")
    print("Brave smoke test complete")
    print(f"results_returned: {len(results)}")
    print(f"usage_recorded: {after_summary['requests_used_today'] - before}")
    print(f"estimated_cost_today: ${after_summary['estimated_cost_today']:.3f}")
    print(f"api_key_masked: {service.masked_api_key()}")
    for idx, item in enumerate(results[:5], start=1):
        print(f"{idx}. {item['title']} | {item['url']}")


if __name__ == "__main__":
    main()
