# Sales Research Agent System

Local, human-in-the-loop lead research for a real-estate automation and implementation agency.

The system helps you import potential high-ticket real estate prospects, audit their public websites, identify lead-response gaps, score fit, review leads manually, and export clean outreach-ready research documents.

## What It Does

- Imports leads from manual CSV uploads and manual business/website lists.
- Runs Global Lead Hunter research from a target country/city/niche without requiring uploads.
- Visits public business websites only after your confirmation.
- Researches public founder/owner/CEO names from official company pages when enabled.
- Checks robots.txt where applicable before website audits.
- Audits lead-capture gaps such as missing forms, no booking flow, no live chat, no chatbot, weak CTAs, hidden phone numbers, slow pages, and poor mobile signals.
- Scores leads from 0 to 100 using high-ticket fit and lead-response weakness.
- Generates a professional pain point, pitch angle, and suggested first message.
- Requires human review before export.
- Exports approved leads to CSV, JSON, Markdown, and DOCX.
- Logs source decisions, blocks, audits, scores, reviews, and exports in SQLite and `logs/sales_agent.log`.

## Lead Quality Rules (Evidence-Gated Tiers)

Every tier label must be backed by real evidence:

- **Tier 1: Contact immediately** requires a completed website audit (not blocked/errored), a verified contact path (email must be SMTP-verified `deliverable`; phone/WhatsApp/form must come from the official site), ICP fit >= 85, and a clear trigger.
- Blocked or missing audits cap the ICP score at 75 and can never produce Tier 1. Placeholder audit text ("unable to evaluate without bypassing access controls") is never treated as evidence.
- Websites that block the bot (HTTP 401/403/429, captcha) go to **manual review** instead of being rejected — established companies often block bots.
- Email verification runs automatically for every new lead with a public email.
- Every lead gets a plain-English `why_good_lead` line (who they are, why now, best contact with verification status, the observed opportunity, and any caution).

To re-grade all existing leads after rule changes:

```powershell
.\.venv\Scripts\python.exe scripts\recalculate_lead_quality.py
```

Use `--dry-run` to preview and `--skip-email-verification` to skip the email backfill. A DB backup is recommended first (`data/backups/`).

## What It Does Not Do

- It does not send emails, DMs, WhatsApp messages, forms, or outreach automatically.
- It does not scrape login-gated platforms, personal profiles, captchas, paywalls, or anti-bot protected pages.
- It does not scrape Google Maps, LinkedIn, Apollo, Hunter, Lusha, Meta, or RERA portals directly.
- It does not collect private personal data.
- It does not bypass website restrictions.
- It is not a spam bot or mass-scraping tool.

## Project Structure

```text
sales-agent-system/
  app/
    agents/
    connectors/
    core/
    models/
    services/
    ui/
    main.py
  data/
  exports/
  logs/
  tests/
  .env.example
  requirements.txt
  README.md
```

## Install

Requires Python 3.10 or newer.

```powershell
cd sales-agent-system
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Playwright browser install for public website auditing:

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

Copy `.env.example` to `.env` if you want to customize database path, timeout, rate limit, search provider keys, or Playwright usage. The Global Lead Hunter uses Chromium for normal public website auditing when available, but it does not use your personal Chrome profile, cookies, logged-in accounts, stealth tools, captcha bypass, or protected pages.

## Fix broken `.venv` on Windows

Python virtual environments are tied to the base Python installation that created them. On Windows, `.venv\pyvenv.cfg` stores a `home` path pointing to that Python install, and `.venv\Scripts\python.exe` depends on it. If that base Python was removed or moved, the correct fix is to recreate `.venv`, not patch the old launcher.

If `.venv\Scripts\python.exe` is broken:

1. Install Python 3.12 from [python.org](https://www.python.org/downloads/) if `py` or `python` is missing.
2. During install, select `Add python.exe to PATH`.
3. From the project root, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1
```

The repair script:

- stops the local backend/frontend if they are running
- keeps `.env` intact
- deletes and recreates only `.venv`
- upgrades pip
- installs `requirements.txt`
- installs Playwright Chromium
- verifies `.venv\Scripts\python.exe`
- runs `test_system.py` and `pytest`

Do not commit `.env`. It may contain your Brave Search API key and should stay private. `scripts\recreate_venv.ps1` does not delete `.env`.

### Brave Search API

Brave Search API is supported as a metered discovery provider. Keep the key secret and do not commit `.env`.

```powershell
Copy-Item .env.example .env
```

Then edit `.env`:

```env
BRAVE_SEARCH_API_KEY=your_key_here
BRAVE_SEARCH_ENABLED=true
BRAVE_SEARCH_MONTHLY_BUDGET_USD=25
BRAVE_SEARCH_COST_PER_REQUEST=0.005
BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT=5000
BRAVE_SEARCH_MONTHLY_SOFT_LIMIT=4000
BRAVE_SEARCH_MONTHLY_HARD_STOP=5000
BRAVE_SEARCH_MAX_REQUESTS_PER_RUN=50
BRAVE_SEARCH_MAX_REQUESTS_PER_DAY=100
BRAVE_SEARCH_MAX_REQUESTS_PER_TASK=1
BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD=2
BRAVE_SEARCH_RESULTS_PER_QUERY=10
BRAVE_SEARCH_DELAY_SECONDS=1.2
```

With the default limits, one run can use at most 50 Brave requests, estimated at `$0.25` when `BRAVE_SEARCH_COST_PER_REQUEST=0.005`. The daily cap is 100 requests, estimated at `$0.50`. The $25/month budget equals roughly 5,000 theoretical requests, with a soft warning at 4,000 requests and a hard stop at 5,000 requests. Start with 25-50 requests per run, review lead quality, then raise per-run/day limits only if the results are useful.

Before a run, the dashboard shows:

- Brave enabled status and usage/budget counters. The dashboard does not display API key status or masked key values.
- Requests used today, this month, and in the selected run.
- Cost today, cost this month, remaining monthly budget, and estimated max cost for the run.
- Monthly soft limit, hard stop status, and projected monthly spend warning.
- Per-run, per-day, per-task, and per-lead limits.
- Last API status or error.

Brave search results are candidate URLs only. They still pass through official website verification, contact path validation, quality gates, dedupe, review, and fresh-only export rules. Normal tests use mocked Brave responses and do not call the live API. If the key is exposed, rotate it in Brave immediately.

Optional one-request live smoke test after configuring `.env`:

```powershell
.\.venv\Scripts\python.exe scripts\brave_smoke_test.py
```

### Google Custom Search API Optional Fallback

Google Custom Search can be configured as an optional metered fallback/secondary discovery provider. Brave remains the primary provider by default. Google CSE is only used when configured and Brave is unavailable, disabled, or blocked by a provider limit/rate limit.

Add these to `.env` only if you want this fallback:

```env
GOOGLE_CSE_API_KEY=your_google_key_here
GOOGLE_CSE_ENGINE_ID=your_search_engine_id_here
GOOGLE_CSE_ENABLED=true
GOOGLE_CSE_MAX_REQUESTS_PER_RUN=25
GOOGLE_CSE_MAX_REQUESTS_PER_DAY=50
GOOGLE_CSE_MAX_REQUESTS_PER_TASK=1
GOOGLE_CSE_RESULTS_PER_QUERY=10
GOOGLE_CSE_DELAY_SECONDS=1.2
GOOGLE_CSE_COST_PER_REQUEST=0.005
```

Google CSE calls are recorded in `api_usage` with provider `google_cse`. Duplicate query memory is checked before a paid request, and blocked/skipped calls are recorded with `requests_used=0`.

Google CSE results are candidate URLs only. They are never saved as leads directly and must pass the same official website verification, contact path validation, quality gates, dedupe, human review, and fresh-only export rules as Brave results.

### Portal Seed Discovery

For UAE and India research, the search connector can add a small number of portal seed queries against approved public portal domains using the configured search API. This is not portal scraping.

Supported portal seed targets:

- UAE: `propertyfinder.ae`, `bayut.com`
- India: `99acres.com`, `housing.com`, `magicbricks.com`, `justdial.com`, `sulekha.com`

Portal results are used only as source hints. The app only converts a portal search result into a candidate when the public search result title/snippet visibly includes an official company website. The portal page itself remains excluded from official website verification and is not exported as the lead.

Rules:

- Do not log in to portals.
- Do not bypass access controls, captcha, rate limits, or blocked pages.
- Do not export portal profile/listing URLs as company websites.
- Always verify the extracted official website before a record can pass quality gates.

### Optional Registry / Authority Verification

Registry verification is an optional manual/public-data layer for markets where official real estate registry checks are useful.

Supported authority families:

- UAE: DLD/RERA-style public registry evidence.
- India: state RERA-style public registry evidence, including MahaRERA, Karnataka RERA, Haryana RERA, Delhi RERA, Telangana RERA, Tamil Nadu RERA, and Gujarat RERA labels.

Safety rules:

- The app does not scrape registry portals.
- The app does not bypass login walls, captcha, blocked pages, or access controls.
- Registry rows must come from official public downloads/APIs/pages or human-provided official records.
- If official registry data is unavailable, the lead is marked `manual_registry_review_needed` instead of failing the run.
- A strong registry match can add a small scoring boost and slightly improve official website confidence only when company/brand and location match strongly.
- Ambiguous, weak, unavailable, or unsupported registry checks require manual review and do not block normal lead processing.

Registry fields are included in the internal research export, not the simplified sales action export.

### Trigger And Opportunity Intelligence

Account intelligence is generated from already collected public business evidence, website audit signals, contact paths, and optional HTML already reviewed by the existing pipeline.

It detects practical “why now” signals such as:

- new launch / off-plan / coming-soon project language
- register-interest paths
- EOI wording
- payment-plan messaging
- active project pages
- weak or basic inquiry forms
- visible CRM/form tooling such as HubSpot, Salesforce, Zoho, Typeform, or Jotform
- live chat or WhatsApp without visible structured qualification

The app also calculates an internal reachability pre-score. Sales/enquiry emails, WhatsApp, valid phone, contact forms, and inquiry forms rank higher than media/PR inboxes or weak generic paths.

Observed tooling is used only to shape manual sales strategy notes. Example: if HubSpot or Salesforce forms are visible, the objection response positions the offer as better qualification/routing inside the existing CRM process, not as a replacement. No messages are sent automatically.

### Smart Memory And Re-Research

The app keeps domain/query/lead memory so repeat runs do not waste API budget or create duplicate output. Phase 13 adds dynamic re-research rules:

- No public contact path or incomplete data: retry after 30 days.
- Exported Tier 1 lead: recheck after 60 days.
- Wrong location, manual rejection, archive, or do-not-export: no automatic recheck.
- Records older than 90 days without fresh signals are labeled stale and become eligible for re-research.
- Fresh launch/register-interest/EOI/payment-plan signals mark exported leads as `updated_after_export` so they can appear in updated-since-last-export scope.

Freshness fields stored on leads:

- `freshness_score`
- `stale_lead_label`
- `next_research_at`
- `re_research_reason`

These are internal/review fields. Sales-facing exports stay plain English and add a simple note when a record is stale.

## Run the Dashboard

```powershell
streamlit run app/ui/streamlit_app.py
```

Open the local URL shown by Streamlit. The dashboard includes:

- Sources: upload CSV, paste manual business/website lists, or run Global Lead Hunter.
- Global Lead Hunter: enter country, region, city, niche, target type, depth, and quality settings; the system searches, verifies official websites, finds public business contact paths, validates sources, audits gaps, and rejects weak/random candidates.
- Leads: view discovered and researched leads.
- Intelligence: view CEO-level account briefs, ICP fit, lead tiers, trigger evidence, score breakdowns, offer match, and sales strategy.
- Review: approve, reject, edit, bulk approve, or re-run audit.
- Exports: create non-empty approved lead DOCX, CSV, JSON, Markdown, Tier 1/Tier 2 CSVs, and the CEO account intelligence DOCX report. Rejected leads can be exported separately for debugging.
- Logs: inspect source, safety, audit, score, review, and export activity.
- Settings: configure connector enabled status and rate limits.

The dashboard shows backend connection status in the sidebar. Set `BACKEND_URL` in `.env` if you run FastAPI on a different port.

## Research Run Memory

Each Global Lead Hunter run now gets a tracked `research_runs` record. The database also remembers searched queries, visited domains, export history, and lead run ownership so new research does not silently mix with old data.

- Existing leads are safely assigned to a `Legacy imported data` run during migration.
- New researched leads store `first_seen_run_id`, `last_seen_run_id`, `current_run_id`, `normalized_domain`, `normalized_company_name`, and export lifecycle fields.
- Repeated queries/domains in the same run are skipped.
- Rejected sources use cooldowns instead of permanent bans.
- Final approved exports default to the current/latest research run unless selected leads are explicitly exported.

Developers can create a run from code with:

```python
from app.core.database import create_research_run

run_id = create_research_run(conn, run_name="Dubai developer research", target=research_target)
```

## Search Task Queue

The queue planner creates structured search tasks before any browsing starts. It rotates country/state/city/area, target type, and query template so the system does not search one city or one query pattern repeatedly.

- Built-in country plans are included for the United States, United Arab Emirates, India, and United Kingdom.
- Unknown countries still get generic search tasks from the country/city/niche input instead of failing.
- Duplicate `final_query` values are blocked per run.
- `get_next_search_task(run_id)` returns the best pending task while skipping completed, cooldown, and already-searched queries.
- Task quality score is calculated as `verified_leads_found * 20 + leads_found * 5 - duplicate_count * 5 - rejected_count * 3 - timeout_count * 2`.

From code:

```python
from app.agents.country_research_planner import CountryResearchPlanner

result = CountryResearchPlanner().create_queue(
    conn,
    country="United States",
    target_verified_leads=25,
    niche="luxury real estate brokerage",
    high_ticket_mode=True,
    research_depth="deep",
)
```

## Controlled Autonomous Batch Runner

The autonomous runner consumes a `search_tasks` queue for one research run. It is a bounded batch runner, not 24/7 automation.

Default safety limits:

- `target_verified_leads = 100`
- `max_search_queries = 300`
- `max_pages_total = 2000`
- `max_runtime_minutes = 180`
- `max_consecutive_errors = 10`
- `max_retries_per_task = 2`
- `delay_between_searches_seconds = 5`
- `delay_between_website_visits_seconds = 2`

Start a controlled run from Python:

```python
from app.core.database import get_connection
from app.core.security_guard import SecurityGuard
from app.services.autonomous_research_runner import run_autonomous_research

conn = get_connection()
guard = SecurityGuard(conn=conn)
result = run_autonomous_research(run_id=1, guard=guard, confirmed=True)
print(result)
```

Pause, resume, or stop a run:

```python
from app.core.database import pause_run, resume_run, stop_run

pause_run(conn, run_id=1)
resume_run(conn, run_id=1)
stop_run(conn, run_id=1)
```

The runner saves progress after every task, skips repeated queries/domains through the memory layer, updates existing leads instead of creating duplicate rows, and stops safely on target reached, runtime/page/search limits, no pending tasks, pause/stop, or repeated errors.

### Dynamic Research Depth

Autonomous runs use staged depth control:

- Level 1: candidate URL/title/snippet check.
- Level 2: official website, real-estate relevance, and location verification.
- Level 3: public business contact discovery.
- Level 4: company social enrichment when the candidate is strong enough.
- Level 5: website audit for lead-capture gaps.
- Level 6: account brief, offer match, and sales strategy.

Page budget adapts to confidence:

- Low candidates: up to 3 pages, stop when official confidence is below 50.
- Medium candidates: up to 6 pages for limited contact discovery.
- Strong candidates: up to 12 pages with contact discovery and website audit.
- Tier 1 candidates: up to 20 pages with full social enrichment and account strategy.

Timeout defaults:

- Search timeout: 30 seconds.
- Page load timeout: 30 seconds.
- Selector timeout: 8 seconds.
- Total domain timeout: 120 seconds.
- Total task timeout: 10 minutes.

Timeouts and browser crashes are logged, partial data is saved where available, and the runner continues safely. The browser policy remains Chromium-only, headless by default, with no personal browser profile, cookies, stealth plugins, captcha bypass, or login sessions.

### Runtime Stability and Resume

Autonomous runs now keep a durable checkpoint and per-item state:

- Checkpoint fields track current/last task, current/last item, completed/failed/skipped counts, new/updated records, duplicate skips, consecutive errors, and the last simple error summary.
- Item states track each candidate by stable domain/item key: `processing`, `completed`, `skipped_duplicate`, `skipped_low_quality`, `partial`, `failed`, or `needs_manual_review`.
- Completed tasks are not selected again in the same run.
- Completed/skipped items are not processed again in the same run.
- Interrupted `running` tasks are converted to retry-safe state on resume.
- Processing items from an interrupted run are saved as `partial` instead of being lost.

Default controlled-run limits:

- Runtime: 180 minutes.
- Tasks per run: 300.
- Items per run: 2000.
- Consecutive errors: 10.
- Retries per task: 2.
- Task timeout: 600 seconds.
- Item timeout: 120 seconds.
- Delay between tasks: 5 seconds.
- Delay between items: 2 seconds.

Progress can be inspected with `get_run_progress(conn, run_id)`. User-facing summaries use clean wording such as “Task failed and was skipped” or “Item was saved as partial”; raw technical failures stay in internal logs, not sales exports or outreach text.

### Dynamic Processing Effort

The runner also stores processing effort fields on leads:

- `effort_level_reached`
- `processing_completion_status`
- `partial_processing_reason`
- `safe_summary`
- `last_processing_stage`
- `processing_time_seconds`

Effort levels:

- Level 1: basic candidate check.
- Level 2: core company/website/location/relevance verification.
- Level 3: required public business field/contact-path review.
- Level 4: enhanced review using existing audit/social/review modules.
- Level 5: account summary and safe sales strategy.

Low-quality, duplicate, already-exported, wrong-location, weak-identity, weak-relevance, and no-contact-path records stop early or require manual review. Tier 1 and “ready for manual outreach” gates require the record to reach enhanced/account review, have complete processing status, and pass the existing verification/contact/validation checks.

### Overnight Scheduled Sessions

Overnight scheduling is a bounded one-shot session workflow. It is not a 24/7 loop. Each scheduled launch starts or resumes one scheduler session, respects the existing runtime/task/item/API budgets, saves checkpoints, writes a yield report, then exits.

Run one controlled overnight-style session manually:

```powershell
.\.venv\Scripts\python.exe scripts\run_overnight_session.py
```

Register a daily Windows Task Scheduler task:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_overnight_task.ps1 -At 22:00
```

Optional bounded-session overrides:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_overnight_task.ps1 `
  -At 22:00 `
  -TargetRecords 100 `
  -RuntimeMinutes 180 `
  -MaxTasks 300 `
  -MaxItems 2000 `
  -MaxProviderRequests 50
```

Operational rules:

- Every scheduled launch is one session only.
- Existing scheduler queue, checkpoint, dedupe, cooldown, and fresh-only export rules stay active.
- The effective task cap is limited by `MaxProviderRequests`, so an overnight task cannot burn through the search budget.
- If the target, runtime, task, item, provider, failure, or API budget limit is reached, the session stops or pauses safely.
- Run yield reports are saved to `exports/run_yield_report_run_[run_id]_[date].csv` and `.md`.
- The scheduler does not send email, WhatsApp, DMs, form submissions, or any other outreach.

## Run Frontend + Backend Together

Recommended Windows startup:

```powershell
.\scripts\start_all.ps1
```

This creates `.venv`, installs requirements, starts FastAPI on `http://127.0.0.1:8000`, starts Streamlit on `http://127.0.0.1:8501`, and writes logs to `.run/backend*.log` and `.run/frontend*.log`.

Stop both local services:

```powershell
.\scripts\stop_all.ps1
```

## Run the FastAPI Backend

```powershell
uvicorn app.main:app --reload
```

## React Dashboard Preview

Phase 17 adds a separate React dashboard preview in `frontend/`. Streamlit remains available on `http://127.0.0.1:8501`; this React app is a replacement candidate that talks to FastAPI only and does not change the backend research logic.

Install and run:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Default URL:

```text
http://127.0.0.1:5173
```

Or start it from the project root with the stable preview server:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_react_frontend.ps1
```

For hot-reload development instead:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_react_frontend.ps1 -Mode dev
```

The React dashboard uses:

- Dashboard
- Find Leads
- Review Leads
- Export
- Runs
- Memory
- Settings

Important behavior:

- It uses `VITE_API_BASE_URL` or defaults to `http://127.0.0.1:8000`.
- It defaults exports to `current_run_only`.
- It does not show old records before a run is started or explicitly selected.
- It does not display Brave API key status, masked key values, or the real key.
- It does not send emails, WhatsApp messages, DMs, form submissions, connection requests, or comments.
- Streamlit remains available until the React dashboard passes the same live workflow checks.

React checks:

```powershell
cd frontend
npm.cmd run build
npm.cmd run test:e2e
```

## Frontend API Contract

The Streamlit app is still the current frontend, but the main operator workflow now has a FastAPI control layer that can be used by a future React/Next dashboard. Prefer the endpoints below for new frontend work instead of calling local Python services directly.

Base URL:

```text
http://127.0.0.1:8000
```

### Health And System Status

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Confirms the local backend is running. |
| `GET` | `/system/check` | Returns simple system readiness plus technical details for expanders. |
| `GET` | `/brave/status?run_id={id}` | Returns Brave enabled status, request counters, budget counters, and latest API status. |
| `GET` | `/brave/estimate?run_id={id}` | Returns max request/cost estimate before starting a run. |

Frontend behavior:

- Show `Ready`, `Needs attention`, or `Failed` from `/system/check`.
- Do not show the Brave API key in the UI.
- Show Brave request and cost estimates before starting a run.

### Run Lifecycle

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/runs?include_legacy=false&limit=100` | Lists research runs and the latest run. |
| `POST` | `/runs` | Creates a new run and returns `run_id`, run data, summary, and save confirmation. |
| `GET` | `/runs/{run_id}` | Returns run metadata, progress, and current summary. |
| `POST` | `/runs/{run_id}/plan` | Creates search tasks for the selected run. |
| `GET` | `/runs/{run_id}/tasks` | Lists task queue rows for the run. |
| `POST` | `/runs/{run_id}/start` | Starts the controlled runner as a background job. Requires `{ "confirmed": true }` and returns immediately. |
| `GET` | `/runs/{run_id}/job` | Returns the process-local background job state for the run. |
| `GET` | `/runs/{run_id}/job/progress` | Returns background job state plus saved checkpoint/progress data for polling. |
| `POST` | `/runs/{run_id}/job/cancel` | Requests safe cancellation and marks the run stopped. |
| `POST` | `/runs/{run_id}/pause` | Pauses a run safely. |
| `POST` | `/runs/{run_id}/resume` | Resumes a paused run. |
| `POST` | `/runs/{run_id}/stop` | Stops a run safely. |
| `GET` | `/runs/{run_id}/progress` | Returns saved run progress/checkpoint counts. |
| `GET` | `/runs/{run_id}/summary` | Returns current run summary counts for cards. |
| `GET` | `/runs/{run_id}/results?result_filter=all` | Returns current-run records plus plain sales/action rows. |
| `GET` | `/runs/{run_id}/yield-report` | Returns run productivity analysis and recommended next action. |

Create-run request body:

```json
{
  "run_name": "Dubai developer run",
  "country": "United Arab Emirates",
  "state_region": "",
  "city": "Dubai",
  "area": "",
  "niche": "real estate",
  "target_type": "developer / premium brokerage",
  "high_ticket_mode": true,
  "research_depth": "deep",
  "target_verified_leads": 10,
  "max_search_queries": 20,
  "max_pages_total": 150,
  "max_runtime_minutes": 30,
  "max_tasks_per_run": 20,
  "max_items_per_run": 150
}
```

Start-run request body:

```json
{ "confirmed": true }
```

Run results filters:

- `all`
- `needs_review`
- `ready_to_export`
- `rejected_skipped`
- `existing_reused`

Frontend behavior:

- Store the returned `run_id` as the current run.
- After create-plan, show task count and cost estimate.
- After start-run returns, poll `/runs/{run_id}/job/progress`, `/runs/{run_id}/summary`, and `/runs/{run_id}/results` while the run is active.
- Show saved partial records from `/runs/{run_id}/results` during long runs. The job layer is process-local; durable progress remains in the run/checkpoint tables so a restarted backend can resume from pending work.
- When a run reaches `completed`, `paused`, `stopped_by_user`, or `failed`, show the run-end summary before normal page content until the operator dismisses it.
- Run-end summaries should show leads found, usable leads, rejected records, reused records, duplicate skips, Brave requests, estimated Brave cost, and the recommended next action.
- Local completion notices are local-only toast/sound signals. The app does not send email, WhatsApp, DMs, form submissions, or external notifications.

### Review Workflow

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/review/queue?run_id={id}&scope=current_run` | Returns needs-review, approved-ready, and rejected groups. |
| `POST` | `/leads/{lead_id}/review-action` | Applies a review action and returns the updated lead/record. |

Review action request body:

```json
{
  "action": "approve",
  "notes": "Approved from operator dashboard."
}
```

Supported actions:

- `approve`
- `reject`
- `needs_review`
- `needs_more_research`
- `save_for_later`
- `do_not_export`
- `archive`
- `unarchive`

Frontend behavior:

- After any review action, reload `/review/queue`.
- Approved records should disappear from Needs Review immediately.
- Outreach messages are drafts only. The API does not send email, WhatsApp, DMs, or form submissions.

### Export Workflow

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/exports/preview` | Returns selected/skipped counts and explicit selected lead IDs. |
| `POST` | `/exports/generate` | Generates a file and returns the local file path plus export summary. |
| `GET` | `/exports` | Lists export history. |

Export preview/generate request body:

```json
{
  "export_scope": "current_run_only",
  "selected_run_id": 24,
  "selected_lead_ids": null,
  "allow_reexport": false
}
```

Generate export adds `export_type`:

```json
{
  "export_type": "sales_action_csv",
  "export_scope": "current_run_only",
  "selected_run_id": 24,
  "selected_lead_ids": null,
  "allow_reexport": false
}
```

Supported export scopes:

- `current_run_only`
- `never_exported_only`
- `updated_since_last_export`
- `selected_leads_only`
- `all_approved_reexport`

Supported export types:

- `sales_action_csv`
- `sales_action_docx`
- `internal_research_csv`
- `simple_sales_csv`
- `simple_sales_docx`

Frontend behavior:

- Default to `current_run_only`.
- Always call `/exports/preview` before `/exports/generate`.
- Warn before `all_approved_reexport`.
- Do not display internal/debug export columns in the sales table.

### Memory And History

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/memory` | Returns researched domains, search/task history, export history, duplicate merge history, and skipped records. |
| `POST` | `/memory/cooldown/clear` | Clears a local cooldown for a domain/query/item. |

Memory request body:

```json
{
  "run_id": 24,
  "country": "",
  "city": "",
  "status": "all",
  "exported": "all",
  "duplicate": "all",
  "cooldown": "all"
}
```

Cooldown clear request body:

```json
{
  "memory_type": "domain",
  "identifier": "example.com"
}
```

Frontend behavior:

- Keep Memory as a visibility/control page, not a discovery page.
- Show cooldown-only rows in diagnostics, not in the sales action table.

### Legacy Endpoints

These endpoints still exist for compatibility with older scripts and internal tools:

- `GET /connectors`
- `GET /permission/{connector_name}`
- `GET /leads`
- `POST /research/smart-web`
- `POST /research/global-lead-hunter`
- `POST /leads/{lead_id}/audit`
- `POST /leads/{lead_id}/decision-maker`
- `POST /review/{lead_id}/{decision}`
- `POST /exports`
- `GET /logs`

For a new React/Next dashboard, use the run/review/export/memory control endpoints above first.

## Future React/Next Migration Checklist

Build a replacement frontend only after the API layer remains stable under normal use.

Recommended pages:

- Dashboard: call `/system/check`, `/brave/status`, `/runs`, and latest `/runs/{run_id}/yield-report`.
- Find Leads: call `/runs`, `/runs/{run_id}/plan`, `/brave/estimate`, `/runs/{run_id}/start`, poll `/runs/{run_id}/job/progress`, then read `/runs/{run_id}/summary` and `/runs/{run_id}/results`.
- Review Leads: call `/review/queue` and `/leads/{lead_id}/review-action`.
- Export: call `/exports/preview`, `/exports/generate`, and `/exports`.
- Runs: call `/runs`, `/runs/{run_id}`, `/runs/{run_id}/tasks`, pause/resume/stop endpoints, and `/runs/{run_id}/yield-report`.
- Memory: call `/memory` and `/memory/cooldown/clear`.
- Settings: read `/brave/status` and local `.env` guidance, but never expose the real API key.

Current API limitations to account for:

- `/runs/{run_id}/start` now returns immediately with a process-local background job state. Poll `/runs/{run_id}/job/progress` for live progress and use saved checkpoint tables as the durable source of truth after backend restarts.
- There is no authentication because this is a local single-user app.
- File paths returned by exports are local machine paths, not downloadable hosted URLs.
- Streamlit has local fallbacks for development; a React/Next frontend should rely on the FastAPI endpoints only.
- Some legacy endpoints remain but should not be the primary contract for new UI work.
- API error responses are plain FastAPI `detail` messages. A polished frontend should map them into friendly operator messages.

Migration steps:

1. Keep FastAPI on `http://127.0.0.1:8000`.
2. Build React/Next pages against the endpoints in this section.
3. Use current-run state as the primary navigation context.
4. Default exports to `current_run_only`.
5. Hide internal/debug fields by default.
6. Keep all outreach as manual draft/copy behavior only.
7. Validate that old leads do not appear before a run is selected.
8. Validate that approved leads disappear from Needs Review immediately.
9. Validate that Sales Action exports stay free of debug/technical wording.
10. Keep Streamlit available until the React/Next dashboard passes the same tests and live acceptance checks.

## CSV Upload Format

Use `data/sample_leads.csv` as a template. Supported columns include:

- `business_name`
- `category`
- `website`
- `location`
- `city`
- `area`
- `contact_page_url`
- `public_phone`
- `public_email`
- `whatsapp_link`
- `facebook`, `instagram`, `linkedin_company`, `youtube`
- `source_url`
- `notes`

The system deduplicates by business name, website domain, and phone number.

## Global Lead Hunter

Use this when you do not want to upload a CSV.

1. Open the Sources tab.
2. Select Global Lead Hunter.
3. Enter country, state/region, city, area, niche, target type, and max leads.
4. Choose High-Ticket Mode, research depth, max search queries, max pages per website, browser mode, and rate limit.
5. Confirm the Global Lead Hunter safety notice.
6. Confirm the public website visit safety notice.
7. Confirm the decision-maker safety notice.
8. Start research.

The workflow searches public web results, removes obvious non-official sources such as social networks, search pages, portals, listicles, and low-quality directories, verifies official business websites, discovers public business contact paths, validates sources, audits website gaps, scores the fit, and rejects weak/random candidates. It supports custom country/city input, includes preset dropdowns covering 100+ city/area combinations, and adapts query wording for markets such as India, UAE, USA, and UK. When public search returns no parseable results, the system uses a limited verified official-site fallback for supported high-value markets.

Research depth:

- `fast`: search, official website verification, and basic public contact discovery.
- `deep`: multiple query variations, official page checks, secondary contact search, validation, website audit, scoring, and pitch angle.

Recommended search setup:

- Best: add `BRAVE_SEARCH_API_KEY` in `.env` for official Brave Search API usage.
- Optional: add `BING_SEARCH_API_KEY` for Bing Web Search API usage.
- Default: `ENABLE_PUBLIC_SEARCH_FALLBACK=true` uses a low-volume public search fallback when no API key is configured.

The system still will not scrape Google Maps, LinkedIn, captchas, login pages, paywalls, or private personal data.

If no public business email is found, the lead is marked `email_status = not_found_publicly` and the best compliant contact path is used instead: contact form, phone, WhatsApp, company LinkedIn page, or official inquiry page.

## Decision-Maker Research

When enabled, the system checks only official public company pages such as About, Team, Leadership, Management, and Contact pages.

It stores:

- decision-maker name
- title
- source URL
- public email or phone only when explicitly published on an official company page

It does not scrape personal LinkedIn profiles, private emails, private mobile numbers, login-only pages, or enrichment platforms without approved API access.

## Manual Website List Format

Paste one lead per line:

```text
Aurum Heights Developers | https://example.com | Mumbai | Worli
PrimeNest Signature Realty | https://example.org | Gurugram | Golf Course Road
```

Website audits are optional and require confirmation because they make external public-page requests.

## Review Workflow

The workflow is:

1. Select source type.
2. Review the safety notice.
3. Confirm before any collection or website visit.
4. Import candidates.
5. Deduplicate leads.
6. Audit public websites.
7. Score high-ticket fit.
8. Generate pain point and pitch angle.
9. Review each lead manually.
10. Export approved leads.

Final exports are quality-gated. Approved lead export includes only leads that are approved, verified or partially verified, have an official website, have at least one public contact path, include a clear website gap, include a pitch angle, are not duplicates, and are not rejected. Rejected leads can be exported separately for debugging.

## Fresh Export Scopes

Clean sales exports are run-scoped and idempotent by default. Supported scopes:

- `current_run_only`: default; exports only leads discovered or meaningfully updated in the selected run.
- `never_exported_only`: exports qualified leads with no export history.
- `updated_since_last_export`: exports previously exported leads only when new useful information was saved.
- `selected_leads_only`: exports only explicit lead IDs.
- `all_approved_reexport`: exports old approved leads too, but requires explicit confirmation.

Simple sales exports use plain-English columns only and filenames like:

- `simple_sales_export_run_[run_id]_[date].csv`
- `simple_sales_export_run_[run_id]_[date].docx`

Internal research exports use:

- `internal_research_export_run_[run_id]_[date].csv`

After a successful export, each lead stores `export_status = exported`, `last_exported_at`, `last_export_id`, increments `export_count`, and clears `updated_since_last_export`. If useful lead data changes later, the lead becomes `updated_after_export`.

Lead statuses are `new`, `researched`, `needs_review`, `approved`, `rejected`, and `exported`.

## Scoring Model

The scoring service starts at 0 and applies the quality-first scoring logic:

- +20 official website verified.
- +15 strong real estate relevance.
- +15 luxury/developer/high-ticket signal.
- +10 correct location match.
- +10 public business email found.
- +10 phone, WhatsApp, or contact form found.
- +10 lead-capture weakness found.
- +10 active project/listing signal.
- +10 multiple validation sources found.
- -40 random, unrelated, or aggregator-only website.
- -30 low official website confidence.
- -25 no contact path.
- -25 wrong location.
- -20 duplicate.
- -15 weak niche match.
- -10 generic search result with weak validation.

Categories:

- 80-100: Hot lead
- 60-79: Warm lead
- 40-59: Maybe lead
- Below 40: Reject unless manually approved

## Compliance Notes

All source connectors pass through `app/core/security_guard.py`.

The guard:

- Blocks disabled connectors.
- Requires human confirmation.
- Checks public URL validity.
- Checks robots.txt where applicable.
- Blocks login, captcha, paywall, dashboard, admin, and account-like URLs.
- Avoids personal LinkedIn profiles.
- Redacts risky long numeric identifiers.
- Logs all key decisions.

Disabled placeholder connectors are included for Google Maps, Meta Ad Library, RERA, LinkedIn Sales Navigator, Apollo, Hunter, and Lusha. They are templates only. Use official APIs, compliant exports, or manual research notes before implementing any of them.

## Sample Files

- Input CSV: `data/sample_leads.csv`
- Example JSON data: `data/example_test_data.json`
- Sample CSV export: `exports/sample_export.csv`
- Sample JSON export: `exports/sample_export.json`
- Sample Markdown export: `exports/sample_export.md`
- Sample DOCX export: `exports/sample_export.docx`
- Global Lead Hunter test data: `data/global_lead_hunter_sample_data.json`

The sample leads are fictional and provided only to verify the local workflow.

## Smoke Test

After installing dependencies:

```powershell
python tests/smoke_workflow.py
```

This initializes SQLite, creates a fictional sample lead, saves a synthetic website audit, generates pitch and score data, approves the lead, and creates a CSV export.

## Automated Tests

```powershell
.\scripts\run_tests.ps1
```

The tests cover:

- SQLite persistence and dedupe.
- Scoring and pitch generation.
- CSV export generation.
- Security guard blocking behavior.

Required functionality test:

```powershell
.\.venv\Scripts\python.exe test_system.py
```

This checks query planning, candidate URL processing, official-site rejection, public email/contact extraction, contact form fallback, dedupe, scoring, ICP fit, trigger detection, evidence storage, offer match, sales strategy, CEO report export, rejected-lead export blocking, CSV/DOCX exports, database saves, and UI compile health.
- FastAPI health, permission, and review endpoints.
- Smart web research query building, official-site filtering, and API confirmation behavior.
- Streamlit view-model flattening and app smoke loading.

## Live Acceptance Test

Run a small controlled real-session acceptance check:

```powershell
.\.venv\Scripts\python.exe scripts\live_acceptance_test.py
```

Default target:

- Country: United Arab Emirates
- City: Dubai
- Niche: real estate
- Target type: developer / premium brokerage
- Target verified records: 10
- Max research tasks: 20
- Max items to review: 150
- Max runtime: 30 minutes
- Export scope: current_run_only

The live acceptance test creates a new research run, creates a small search plan, runs the existing controlled runner, applies existing duplicate prevention and export quality gates, generates fresh-only simple sales CSV/DOCX plus an internal research CSV, and prints a PASS/FAIL report. It does not send outreach and does not add any restricted-source access.

## Database Setup

No separate database server is required. SQLite is built into Python and stores the local database at `data/sales_agent.db` by default.

Useful optional tools:

- DB Browser for SQLite, if you want to inspect tables visually.
- SQLite CLI, if you prefer command-line inspection.

Do not install PostgreSQL/MySQL for this MVP unless you plan to make it multi-user or host it beyond your local machine.

### Database Portability Preparation

SQLite remains the active database. Phase 16 adds repository wrappers so future PostgreSQL work has a clearer boundary without changing current behavior.

Repository facade:

```python
from app.repositories import AppRepositories

repos = AppRepositories(conn)
run_id = repos.runs.create(run_name="Dubai research", country="United Arab Emirates", city="Dubai")
records = repos.leads.full_records()
tasks = repos.search_tasks.list(run_id=run_id)
```

Current repository groups:

- `repos.runs`: research run lifecycle, progress, checkpoints, pause/resume/stop.
- `repos.leads`: lead upsert, lookup, updates, run assignment, export selection.
- `repos.search_tasks`: queue creation, selection, status updates.
- `repos.exports`: export history records and lead export marking.
- `repos.scheduler`: scheduler settings, state, and progress.

Capability report:

```python
from app.core.db_capabilities import get_database_capability_report, postgres_migration_checklist

print(get_database_capability_report(conn))
print(postgres_migration_checklist())
```

SQLite vs future PostgreSQL notes:

- SQLite is best for the current local, single-operator app.
- JSON-like values are currently stored as encoded text.
- Boolean values are mostly integer-backed fields.
- `init_db()` remains the migration entry point and is designed to be idempotent.
- Future PostgreSQL work should replace repository implementations and metadata queries, not the lead-search or export business logic.
- PostgreSQL migration is still future work; do not switch the default database until rollback/export procedures and dual-engine tests are in place.

## Future Connector Ideas

- Official Google Places API connector.
- Manual Meta Ad Library note importer.
- State-specific RERA public download importer.
- Approved enrichment API connector with strict business-only fields.
- Browser-assisted research checklist that records only user-approved notes.
- Export templates for account-based outreach briefs.
