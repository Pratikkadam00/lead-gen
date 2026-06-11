from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:
    pass

from app.agents.meta_ad_check_agent import MetaAdCheckAgent
from app.agents.portal_seed_agent import PortalSeedAgent
from app.core.database import get_connection, init_db
from app.core.security_guard import SecurityGuard


def host(url: str) -> str:
    return urlparse(url or "").netloc.lower().replace("www.", "")


async def run_portal_checks(guard: SecurityGuard) -> list[dict]:
    agent = PortalSeedAgent(guard)
    checks = [
        ("United Arab Emirates", "Dubai", "PropertyFinder/Bayut"),
        ("India", "Mumbai", "99acres/MagicBricks"),
    ]
    results: list[dict] = []
    for country, city, label in checks:
        try:
            records = await agent.fetch_portal_companies(country, city, max_results=8)
            results.append(
                {
                    "market": f"{country} / {city}",
                    "source_group": label,
                    "status": "ok",
                    "records_found": len(records),
                    "portal_hosts": sorted({host(record.get("source_portal_url", "")) for record in records if record.get("source_portal_url")}),
                    "sample_companies": [record.get("company_name") for record in records[:5]],
                    "official_urls_found": sum(1 for record in records if record.get("official_website_url")),
                }
            )
        except Exception as exc:
            results.append(
                {
                    "market": f"{country} / {city}",
                    "source_group": label,
                    "status": "failed_safely",
                    "records_found": 0,
                    "error": str(exc),
                }
            )
    return results


async def run_meta_check(guard: SecurityGuard) -> dict:
    agent = MetaAdCheckAgent(guard)
    try:
        result = await agent.check_active_ads("Emaar Properties", "AE")
        return {
            "status": "ok",
            "company": "Emaar Properties",
            "country": "AE",
            "active_ads_found": bool(result.get("active_ads_found")),
            "ad_count_estimate": result.get("ad_count_estimate"),
            "check_url": result.get("check_url"),
            "checked_at": result.get("checked_at"),
        }
    except Exception as exc:
        return {
            "status": "failed_safely",
            "company": "Emaar Properties",
            "country": "AE",
            "active_ads_found": False,
            "error": str(exc),
        }


async def main() -> int:
    conn = get_connection()
    init_db(conn)
    guard = SecurityGuard(conn=conn)
    print("LIVE PUBLIC SOURCE SMOKE REPORT")
    print("No outreach is sent. No login, cookies, captcha bypass, or private data access is used.")
    print("")

    portal_results = await run_portal_checks(guard)
    print("Portal directory checks:")
    for row in portal_results:
        print(f"- {row['market']} [{row['source_group']}]: {row['status']}")
        print(f"  records_found={row.get('records_found', 0)} official_urls_found={row.get('official_urls_found', 0)}")
        if row.get("portal_hosts"):
            print(f"  portal_hosts={', '.join(row['portal_hosts'])}")
        if row.get("sample_companies"):
            print(f"  sample_companies={', '.join(str(x) for x in row['sample_companies'] if x)}")
        if row.get("error"):
            print(f"  error={row['error']}")
    print("")

    meta_result = await run_meta_check(guard)
    print("Meta Ad Library active-ad check:")
    print(f"- company={meta_result.get('company')} country={meta_result.get('country')} status={meta_result.get('status')}")
    print(f"  active_ads_found={meta_result.get('active_ads_found')} ad_count_estimate={meta_result.get('ad_count_estimate')}")
    if meta_result.get("check_url"):
        print(f"  check_url={meta_result['check_url']}")
    if meta_result.get("error"):
        print(f"  error={meta_result['error']}")

    conn.close()
    portal_success = any(row.get("records_found", 0) > 0 for row in portal_results)
    meta_success = meta_result.get("status") == "ok"
    if portal_success and meta_success:
        print("")
        print("PASS")
        return 0
    print("")
    print("PARTIAL PASS" if portal_success or meta_success else "FAIL")
    return 1 if not (portal_success or meta_success) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
