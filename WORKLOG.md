# Sales Research Agent System - Worklog

Last updated: 2026-05-17

## Worklog Maintenance Rule

This file must be updated after every meaningful implementation change, test run, architecture change, workflow change, dependency/config change, or known-issue discovery.

Future developers/AI agents should not wait for the user to ask. Before sending a final response for any code/config/test work, update this worklog with:
- what changed
- why it changed
- files or modules affected
- tests run and results
- current limitations or follow-up work
- whether frontend/backend/server state changed

## Current State

This project is a local Sales Research Agent System for high-ticket real estate lead research.

## 2026-05-17 - Post Phase 9 Full QA Sweep + Company Identity Guard

### What Changed

- Ran a full code/test/frontend/live QA sweep after Phase 9.
- Found one live-output quality issue in run `77`:
  - `Emaar Properties` was paired with `https://www.offplan-dubai.com`.
  - This was a company/domain identity mismatch and should not be treated as a clean Sales Action row.
- Added a final company-identity guard to the Sales Action export quality check:
  - company name must overlap the official website domain or be supported by the page/title identity,
  - reserved test domains such as `.example` are ignored so synthetic tests remain valid.
- Added acceptance-test detection for company/domain mismatch rows so future live QA fails this case automatically.

### Why

The first live acceptance score said `STRONG PASS`, but manual QA of the actual exported rows found one bad brand/domain pairing. The correct fix was to block the row, not count it. After the fix, the corrected run `77` export has `9` clean Ready rows. That is a real PASS, but not a strict 10-row STRONG PASS for the latest run.

### Files Changed

- `app/services/export_service.py`
- `app/agents/export_agent.py`
- `scripts/strong_lead_acceptance.py`
- `tests/test_result_quality.py`
- `tests/test_strong_lead_acceptance.py`
- `WORKLOG.md`

### Tests Added / Updated

- Final Sales Action export blocks company names that do not match the official website domain/title identity.
- Strong live acceptance scoring now reports `company_domain_mismatch_rows`.
- Acceptance test covers `Emaar Properties` on `offplan-dubai.com` as a failure.

### Test Results

- `.\.venv\Scripts\python.exe -m pytest tests\test_strong_lead_acceptance.py tests\test_result_quality.py tests\test_discovery_yield.py tests\test_export_flow.py -q`: passed.
- `.\.venv\Scripts\python.exe test_system.py`: passed.
- `.\.venv\Scripts\python.exe -m pytest -q`: passed.
- `.\.venv\Scripts\python.exe -m pytest --collect-only`: `306 tests collected`.
- `npm.cmd run build`: passed.
- `npm.cmd run test:e2e`: passed.

### Frontend QA

- Restarted FastAPI backend and React frontend after code changes.
- Backend health: `{"status":"ok","mode":"local"}`.
- React frontend returned HTTP 200 at `http://127.0.0.1:5173`.
- Browser QA checked Dashboard, Find Leads, Review Leads, Export, and current-run visibility.
- Country/city selector tested live:
  - UAE -> Dubai list loaded,
  - India changed city default to Mumbai and showed India cities,
  - earlier check also verified United States city options.
- Export page showed `Export this run only`, Sales Action export controls, and run `77`.
- Browser console errors: `0`.

### Live Brave QA

Fresh live acceptance command:

```text
.\.venv\Scripts\python.exe scripts\strong_lead_acceptance.py --live --country "United Arab Emirates" --city "Dubai" --max-requests 25 --target-leads 10 --max-runtime-seconds 900 --json
```

Initial run `77` output before the identity guard:

- Brave requests used: `22`
- Estimated cost: `$0.11`
- Raw results returned: `220`
- Candidates found: `41`
- Saved records reused: `9`
- New records created: `1`
- Sales Action rows: `10`
- Ready to contact: `10`
- Quality failure found by manual QA: `Emaar Properties` on `offplan-dubai.com`.

Corrected run `77` export after identity guard:

- Corrected export path: `exports/qa_sales_action_export_run_77_identity_guarded.csv`
- Sales Action rows exported: `9`
- Ready to contact count: `9`
- Wrong-market rows: `0`
- Company/domain mismatch rows: `0`
- Bad email count: `0`
- Unrelated email-domain rows: `0`
- Rows with no contact value: `0`
- Malformed contact rows: `0`
- Fake decision-maker rows: `0`
- Technical/debug text found: `0`
- API key text found: `0`
- Final strict status: `PASS`

Previous Phase 9 run `76` remains a strict `STRONG PASS` after corrections:

- Corrected export path: `exports/phase9_sales_action_export_run_76_corrected.csv`
- Sales Action rows: `10`
- Ready to contact: `10`
- Quality failures: `0`

### Known Limitations

- The latest strict live run `77` is `9` clean rows after removing the bad identity row. That is useful and safe, but not a perfect 10-row result.
- Run `77` hit Brave daily-limit responses after `22` successful requests, so another full 25-request confirmation should be run after the daily counter resets.
- The system is now much closer to the goal, but the honest current answer is: good enough to produce a real manual outreach list, not yet guaranteed 10+ perfect rows every run.

## 2026-05-17 - Strong Lead Phase 9: Yield Push to 10 Sales Action Rows

### What Changed

- Moved controlled live Brave runs onto higher-yield query seeds first:
  - register-your-interest,
  - book-an-appointment,
  - our-projects/contact-us,
  - sales-gallery/request-callback,
  - our-developments/payment-plan,
  - master-community/register-interest.
- Updated the global live runner so `target_leads` is measured against Sales Action-ready rows, not just saved internal records.
- Added fresh canonical record reuse before expensive website reprocessing:
  - fresh Sales Action-ready saved records are reused and linked to the current run,
  - freshly known non-exportable canonical records are skipped internally instead of burning runtime again.
- Fixed one residual company-name artifact:
  - `Nabni_Logo_Footer-img` now displays as `Nabni Developments` using domain brand fallback.
- Fixed WhatsApp normalization for `whatsapp://send?phone=...` links:
  - final Sales Action contact details now export as one clean `https://wa.me/<number>` URL.

### Why

Phase 8 produced clean data but plateaued at `8` Sales Action rows in a 25-request run. The limiting factor was yield and runtime, not request volume. The runner was spending time reprocessing known ready records and counting non-exportable saved records toward the target. Phase 9 changes the workflow so the target is actual call-list output and fresh known-good records are reused safely.

### Files Changed

- `scripts/provider_smoke_test.py`
- `app/agents/global_lead_hunter_agent.py`
- `app/services/export_service.py`
- `app/services/lead_validation_service.py`
- `tests/test_discovery_yield.py`
- `tests/test_result_quality.py`
- `WORKLOG.md`

### Tests Added / Updated

- Provider smoke query plan front-loads Sales Action yield queries.
- Global lead hunter continues past saved-but-non-exportable records until Sales Action-ready target is reached.
- Fresh Sales Action-ready canonical records are reused without reprocessing.
- Logo/footer/image artifact company names fall back to a domain brand.
- `whatsapp://send?phone=...` links normalize to clean `wa.me` URLs.

### Test Results

- `.\.venv\Scripts\python.exe -m pytest tests\test_discovery_yield.py tests\test_result_quality.py -q`: passed.
- `.\.venv\Scripts\python.exe test_system.py`: passed.
- `.\.venv\Scripts\python.exe -m pytest -q`: passed.
- `.\.venv\Scripts\python.exe -m pytest --collect-only`: `304 tests collected`.
- `npm.cmd run build`: passed.
- `npm.cmd run test:e2e`: passed.

### Live Brave Acceptance Result

First Phase 9 live run:

- run_id: `75`
- Brave requests used: `25`
- Estimated cost: `$0.125`
- Sales Action rows: `8` before the Nabni display fix, `9` after local re-score
- Status: `PASS`
- Quality failures: none after local re-score.

Second Phase 9 live run:

- run_id: `76`
- Brave requests used: `25`
- Estimated cost: `$0.125`
- Runtime: about `268` seconds
- Raw results returned: `250`
- Candidates found: `46`
- Saved records reused: `9`
- New records created: `2`
- Duplicate records merged: `2`
- Rejected records: `0`
- Corrected export path: `exports/phase9_sales_action_export_run_76_corrected.csv`
- Sales Action rows exported: `10`
- Ready to contact count: `10`
- Review before contact count: `0`
- Bad email count: `0`
- Wrong-market rows: `0`
- Unrelated email-domain rows: `0`
- Rows with no contact value: `0`
- Malformed contact rows: `0`
- Fake decision-maker rows: `0`
- Technical/debug text in export: `0`
- API key text in export: `0`
- Final status after WhatsApp normalization fix: `STRONG PASS`

### Frontend / Server QA

- Restarted FastAPI backend on `http://127.0.0.1:8000`.
- Restarted React frontend on `http://127.0.0.1:5173`.
- Backend health returned `{"status":"ok","mode":"local"}`.
- Browser QA checked Dashboard, Runs, Find Leads, Review Leads, and Export.
- Run `76` was visible in the live UI.
- Export page showed current-run export flow.
- Browser console errors: `0`.

### Known Limitations

- The strong result depends on recent-memory reuse working correctly. Stale records older than the freshness window still need re-verification before they should be treated as ready.
- Some ready rows still rely on WhatsApp/contact-form routes rather than verified email, which is acceptable for manual outreach but should remain visible in the Sales Action export.

## 2026-05-17 - Strong Lead Phase 8: Live Acceptance QA + Brand/Developer Evidence Fix

### What Changed

- Ran a bounded live Brave acceptance test using the Phase 7 query plan.
- Fixed two live-output quality issues found during that run:
  - saved logo/project-name artifacts such as `dolsevitalogo` now fall back to the actual site/title brand (`Vincitore Realty`),
  - project names that conflict with the official website brand, such as `Radisson Blu` on `bnw.ae`, now fall back to the title/domain brand (`BNW Developments`).
- Tightened developer classification without loosening gates:
  - a record blocked as `Real estate company - needs review` can upgrade to `Real estate developer` only when the public title/company identity has explicit developer/development evidence and is not a listing/portal context.
- Export final-quality checks now use the same dynamic entity upgrade, so a clear H&H-style developer record is not blocked only because an older stored label said `Needs review`.
- Sales Action rows now show the corrected company names and entity labels in the human-facing export.

### Why

Phase 7 improved discovery selection, but the live run still missed the acceptance threshold by one row: `7` Sales Action rows instead of `8`. The blocker was not Brave volume or bad contacts; it was a classification/name-quality issue. H&H Development had clear public developer evidence but was blocked as needs-review. Two exported rows also had weak display names that would hurt outreach trust. Phase 8 fixes those precise failures while preserving all quality and compliance gates.

### Files Changed

- `app/services/lead_validation_service.py`
- `app/services/export_service.py`
- `app/agents/export_agent.py`
- `tests/test_result_quality.py`
- `WORKLOG.md`

### Tests Added / Updated

- Sales Action output replaces saved logo artifact names with stronger title/domain brand names.
- Sales Action output replaces project-name/display-name conflicts with the official site brand.
- Explicit developer-title evidence upgrades a needs-review real estate company to developer only when export quality gates still pass.

### Test Results

- Focused Phase 8 result-quality tests: passed.
- `.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_export_flow.py tests\test_execution_flow.py tests\test_discovery_yield.py -q`: passed.
- `npm.cmd run build`: passed.
- `.\.venv\Scripts\python.exe test_system.py`: passed.
- `.\.venv\Scripts\python.exe -m pytest -q`: passed, 300 tests collected.
- `npm.cmd run test:e2e`: passed.

### Live Brave Acceptance Result

Command:

```text
.\.venv\Scripts\python.exe scripts\strong_lead_acceptance.py --live --country "United Arab Emirates" --city "Dubai" --max-requests 25 --target-leads 10 --max-runtime-seconds 900 --json
```

Live run:

- run_id: `74`
- Brave requests used: `24`
- Estimated cost: `$0.12`
- Raw results returned: `240`
- Candidates found: `60`
- Official websites verified: `10`
- New records created: `10`
- Duplicate records merged: `9`
- Rejected records: `1`
- Provider errors: `0`
- Original live export rows: `7`
- Original acceptance status: `FAIL`
- Failure reason: `Sales Action rows below target: 7 < 8`

After Phase 8 fixes, the same live run data was regenerated and scored:

```text
exports\phase8_sales_action_export_run_74_all_qualified.csv
```

Acceptance result:

- status: `PASS`
- Sales Action rows exported: `8`
- Ready to contact rows: `8`
- Review before contact rows: `0`
- Bad email rows: `0`
- Unknown/not-checked email rows: `3`
- Deliverable/unverifiable/mx-valid rows: `5`
- Wrong-market rows: `0`
- Unrelated email-domain rows: `0`
- Rows with no contact value: `0`
- Malformed contact rows: `0`
- Fake decision-maker rows: `0`
- Do-not-contact rows: `0`
- Ready rows without specific pitch reason: `0`
- Technical/debug text found: `0`
- API key text found: `0`

Corrected Sales Action companies include:

- H&H Development LLC
- Sobha Realty
- Sunrise Developers
- BNW Developments
- MERED
- MH Real Estate
- Vincitore Realty
- AMIS Development

### Live UI + Backend QA

- Restarted backend and React frontend after the patch.
- Backend health: `http://127.0.0.1:8000/health` returned OK.
- React frontend: `http://127.0.0.1:5173` returned HTTP 200.
- Browser QA loaded the dashboard with no `Failed to fetch` state.
- Browser QA opened the Runs page via DOM interaction.
- Runs page showed run `74` as completed.
- Browser console error count: `0`.

### Known Limitations

- This is a `PASS`, not a `STRONG PASS`: the acceptance target minimum is met (`8` rows), but the strong goal remains `10+` Sales Action rows with at least `6` ready rows inside 25 Brave requests.
- The patched export used the run 74 live data after code fixes. A future fresh run should confirm the same behavior without regenerating from already-exported records.

## 2026-05-17 - Strong Lead Phase 7: Sales Action Yield Query Lane

### What Changed

- Added a Sales Action-yield query lane to `CountryResearchPlanner`.
- UAE/Dubai plans now front-load queries that are more likely to produce outreach-ready rows:
  - `register your interest`,
  - `book an appointment`,
  - `our projects`,
  - `sales gallery`,
  - `request callback`,
  - `our developments`,
  - `master community`.
- Added UAE-specific official-site queries with portal exclusions for high-intent developer pages.
- Updated `QueryPlanningAgent` so provider smoke/global search planning also includes these exact-fit/pain-signal queries.
- Updated autonomous runner expansion so a run that is short on final Sales Action rows pivots into these higher-yield query variants.
- Preserved India/RERA/portal source ordering so India runs still include `99acres`, `Housing`, and `MagicBricks` style source discovery early.

### Why

Phase 6 made the run target honest, but it also exposed the core remaining bottleneck: discovery yield. The app needs more final Sales Action-exportable rows inside a bounded Brave budget, not looser quality gates. Phase 7 improves the query queue and expansion path so the run spends requests on official pages that already show contact-route and automation-pain signals.

### Files Changed

- `app/agents/country_research_planner.py`
- `app/agents/query_planning_agent.py`
- `app/services/autonomous_research_runner.py`
- `tests/test_task_queue.py`
- `tests/test_execution_flow.py`
- `tests/test_discovery_yield.py`
- `WORKLOG.md`

### Tests Added / Updated

- Planner front-loads Sales Action-yield queries for UAE.
- Query planner includes Sales Action-intent terms for UAE smoke/global plans.
- Runner expansion includes official-project/contact/callback query variants when internal strong leads are still not Sales Action-ready.
- Existing India portal/RERA planner assertions remain covered by `test_system.py`.

### Test Results

- `.\.venv\Scripts\python.exe -m pytest tests\test_task_queue.py tests\test_execution_flow.py tests\test_discovery_yield.py -q`: passed.
- `.\.venv\Scripts\python.exe test_system.py`: passed.
- `.\.venv\Scripts\python.exe -m pytest -q`: passed, 298 tests.
- `npm.cmd run build`: passed.
- `npm.cmd run test:e2e`: passed.

### Live UI + Backend QA

- Restarted backend and React frontend after the patch.
- Backend health: `http://127.0.0.1:8000/health` returned OK.
- React frontend: `http://127.0.0.1:5173` returned HTTP 200.
- Created a real planner QA run through FastAPI:
  - run_id: `73`,
  - run name: `Phase 7 query yield QA`,
  - market: `United Arab Emirates / Dubai`,
  - target type: `developer / premium brokerage`,
  - Brave/API spend: `0` because this QA created the plan but did not start live discovery.
- Created `50` tasks for run 73.
- First planned queries now include:
  - `Dubai "developer / premium brokerage" "register your interest" official website`,
  - `Palm Jumeirah Dubai "developer / premium brokerage" "book an appointment" contact`,
  - `Downtown Dubai "our projects" "contact us" property developer`,
  - `Dubai Marina "sales gallery" "request callback" property developer`.
- Browser QA loaded the React Dashboard and Runs page against the live backend.
- Runs page showed run 73 with status `created`.
- Browser console error count: `0`.
- Screenshot captured for QA: `.run/phase7_runs_ui.png`.

### Known Limitations

- Phase 7 improves query/task selection and expansion, but it does not guarantee the next live Brave run will reach the final acceptance target by itself.
- No live Brave credits were spent during this phase because the change is planner/expansion logic. The next production QA should run a bounded 25-request Brave test to measure actual Sales Action row lift.

## 2026-05-17 - Strong Lead Phase 6: Sales Action Target Truth + Preview Consistency

### What Changed

- Changed the autonomous runner target logic so a run only stops on target when the selected run has final Sales Action-exportable rows.
- Removed the old false-positive stop behavior where internal `strong_leads_found` could finish a run even when the Sales Action export would produce zero rows.
- Updated run progress so remaining goal is based on final Sales Action rows, not internal strong-candidate count.
- Updated query/task expansion so useful internal candidates that still fail Sales Action quality can trigger additional discovery instead of ending early.
- Fixed `/exports/preview` so Sales Action preview applies the same final quality gates as `/exports/generate`.
- Added preview skip counts/reasons so the API can explain why candidates are not selected for the call list.
- Updated the React Export page to explicitly request `sales_action_csv` preview rules.

### Why

Live QA showed run 70 could complete with `Target Sales Action rows reached` even though the current-run Sales Action export refused to generate a file. That is misleading for the operator. The app now treats the actual Sales Action call-list rows as the business target, so a run is not counted as successful just because it found internally strong but non-exportable records.

### Files Changed

- `app/services/autonomous_research_runner.py`
- `app/main.py`
- `app/agents/export_agent.py`
- `frontend/src/pages/Export.jsx`
- `tests/test_execution_flow.py`
- `tests/test_backend_api.py`
- `test_system.py`
- `WORKLOG.md`

### Tests Added / Updated

- Runner stop condition uses final Sales Action rows, not internal strong lead count.
- Runner expands when a task produces useful internal leads but no final Sales Action rows.
- Export preview now applies Sales Action quality gates and matches generation behavior.
- Legacy `test_system.py` assertion was updated so the old internal-strong stop reason is no longer expected.

### Test Results

- `.\.venv\Scripts\python.exe -m pytest tests\test_backend_api.py::test_export_preview_uses_sales_action_quality_gate -q`: passed.
- `.\.venv\Scripts\python.exe -m pytest tests\test_backend_api.py tests\test_export_flow.py tests\test_execution_flow.py -q`: passed.
- `npm.cmd run build`: passed.
- `.\.venv\Scripts\python.exe test_system.py`: passed.
- `.\.venv\Scripts\python.exe -m pytest -q`: passed, 296 tests.
- `npm.cmd run test:e2e`: passed.

### Live UI + Backend QA

- Restarted backend and React frontend after the patch.
- Backend health: `http://127.0.0.1:8000/health` returned OK.
- React frontend: `http://127.0.0.1:5173` returned HTTP 200.
- Live run checked: `72`.
- Run 72 ended with:
  - `status`: completed,
  - `notes`: `Max pages total reached.`,
  - `queries_used`: `1`,
  - `strong_leads_found`: `3`,
  - `estimated_remaining_to_goal`: `1`.
- This is the correct Phase 6 behavior: the run did not stop as target reached just because internal strong candidates existed.
- Current-run Sales Action preview for run 72 now returns:
  - `candidate_count`: `3`,
  - `selected_count`: `0`,
  - `skipped_count`: `3`,
  - skip reasons: target match needs review and low company-name confidence.
- Current-run Sales Action generation for run 72 consistently returns `No leads matched this sales action export.`
- React Export page shows `Records to export 0` and disables `Export Sales Action File`.
- Browser console error count: `0`.
- Screenshot captured for QA: `.run/phase6_export_preview.png`.

### Known Limitations

- Phase 6 fixes false success reporting and preview/generate mismatch. It does not by itself increase lead volume.
- Run 72 still had no final Sales Action rows because the found records were review-only or lacked enough company/target confidence.
- The next improvement area remains discovery yield and target-specific query expansion so a 25-request run consistently creates enough final Sales Action rows.

## 2026-05-17 - Strong Lead Phase 5: Audit-Driven Automation Pain Signals

### What Changed

- Expanded `WebsiteAuditService` so public website audits identify more concrete automation pain signals:
  - new launch / register-interest / EOI / payment-plan pages without a clear booking path,
  - project/property pages without strong above-the-fold capture,
  - WhatsApp without visible qualification or routing,
  - contact forms without instant response or appointment booking,
  - paid traffic/tracking signals without clear response/booking automation.
- Added trigger-aware Sales Action readiness. Stored account-intelligence triggers such as `whatsapp_without_structured_qualification`, `no_appointment_booking`, `basic_contact_form_only`, and `visible_campaign_tracking` can now support “Ready to contact” only when they describe a real inquiry/routing/booking gap.
- Updated pitch generation so the saved pitch angle is specific to the observed gap instead of always using the old generic speed-to-lead sentence.
- Kept the strict rule intact: a phone/WhatsApp/contact-form lead without a concrete pain signal or usable same-domain email remains `Review before contact`.

### Why

The app needs to produce outreach-ready leads for an automation agency, not just real estate companies with phone numbers. “Ready to contact” should mean there is a clear reason to pitch automation. This phase makes audit evidence and trigger evidence carry that reason into scoring/export, while blocking generic pitch text from upgrading weak rows.

### Files Changed

- `app/services/website_audit_service.py`
- `app/services/export_service.py`
- `app/services/pitch_service.py`
- `app/agents/export_agent.py`
- `app/services/lead_yield_report_service.py`
- `tests/test_result_quality.py`
- `tests/test_database_and_services.py`
- `WORKLOG.md`

### Tests Added

- Website audit detects launch/register-interest content with no appointment-booking path as a concrete gap.
- Stored trigger evidence can make a WhatsApp lead ready only when it describes a specific qualification/routing gap.
- Pitch generation now uses specific WhatsApp/appointment/audit gaps instead of a generic pitch angle.

### Test Results

- Focused result-quality/database tests: passed.
- Python compile check for changed modules: passed.
- `.\.venv\Scripts\python.exe test_system.py`: passed.
- `.\.venv\Scripts\python.exe -m pytest -q`: passed.
- `npm.cmd run build`: passed.
- `npm.cmd run test:e2e`: passed.

### Live UI + Backend QA

- Restarted backend and React frontend.
- Backend health: `http://127.0.0.1:8000/health` returned OK.
- React frontend: `http://127.0.0.1:5173` returned HTTP 200.
- Browser QA loaded Dashboard, Find Leads, Review Leads, Export, Runs, and Health Report with:
  - `Failed to fetch`: not present,
  - browser console errors: `0`.
- Started one tiny live UAE/Dubai QA run:
  - run_id: `70`,
  - source: Brave enabled, portals disabled, Meta disabled,
  - max_search_queries: `1`,
  - max_tasks_per_run: `1`,
  - max_items_per_run: `10`,
  - max_runtime_minutes: `5`.
- Run 70 completed:
  - candidates found: `10`,
  - queries used: `1`,
  - items processed: `1`,
  - verified leads: `1`,
  - export-ready records in yield report: `1`,
  - UI Runs page showed run 70 after data loaded.
- Current-run Sales Action generation for run 70 returned `No leads matched this sales action export` because the only record was target-fit `Needs review`. This is expected strict behavior: unclear target fit and no concrete pain signal should not become a call-list row.

### Acceptance Harness

Existing export scored:

```text
.\.venv\Scripts\python.exe scripts\strong_lead_acceptance.py --export exports\action_records_run_68_2026-05-17.csv
```

Result:

```text
status: FAIL
sales_action_rows_exported: 2
ready_to_contact_count: 2
wrong_market_rows: 0
unrelated_email_domain_rows: 0
rows_with_no_contact_value: 0
malformed_contact_rows: 0
fake_decision_maker_rows: 0
do_not_contact_rows: 0
ready_without_specific_pitch_reason: 0
questionable_ready_contact_rows: 0
technical_debug_text_found: 0
api_key_text_found: 0
```

Failure reason remains volume only:

- Sales Action rows below target: `2 < 8`
- Ready rows below target: `2 < 4`

### Known Limitations

- Phase 5 improves readiness quality and pitch specificity. It does not by itself increase the number of discovered/exportable rows.
- Tiny live run 70 proved the stricter flow does not over-promote unclear records, but it did not produce a Sales Action row. The remaining gap toward the business goal is still discovery yield: enough fresh, exact-fit records with concrete pain signals inside a 25-request run.

## 2026-05-17 - Strong Lead Phase 4: Contact Route Freshness + Trust

### What Changed

- Added a backend contact-route reuse guard in `app/core/database.py`.
- Complete leads on cooldown are no longer automatically skipped/reused when their sales contact route needs a fresh check.
- A known domain is reprocessed instead of reused when:
  - the saved contact route is older than the Sales Action freshness window,
  - the saved email was rejected by verification,
  - the saved email domain does not match the official website,
  - the saved phone status/confidence is weak,
  - the saved WhatsApp route is malformed or cannot normalize cleanly.
- `get_reusable_existing_lead_for_domain()` now returns no reusable row when the canonical lead needs contact recheck.
- `app/services/export_service.py` now treats complete-lead cooldown memory as reused memory for Sales Action freshness checks even when a reusable row was withheld for reprocessing.

### Why

Phase 3 made company identity stricter. Phase 4 prevents stale or questionable contact data from hiding behind cooldown/memory reuse. Cooldown should save budget only when the saved contact route is still fresh and trustworthy. If contact data is stale or suspicious, the app should reprocess the domain instead of exporting old data or showing it as safely reusable.

### Files Changed

- `app/core/database.py`
- `app/services/export_service.py`
- `tests/test_cooldown_rules.py`
- `WORKLOG.md`

### Tests Added

- Stale complete records on cooldown are reprocessed instead of reused.
- Cross-domain email contact records on cooldown are reprocessed instead of reused.
- Reusable existing lead lookup returns `None` when contact recheck is required.

### Test Results

- Focused contact/freshness tests: passed.
- `.\.venv\Scripts\python.exe test_system.py`: passed.
- `.\.venv\Scripts\python.exe -m pytest -q`: passed.
- `npm.cmd run build`: passed.
- `npm.cmd run test:e2e`: passed.

### Acceptance Harness

Command:

```text
.\.venv\Scripts\python.exe scripts\strong_lead_acceptance.py --export exports\action_records_run_68_2026-05-17.csv
```

Result:

```text
status: FAIL
sales_action_rows_exported: 2
ready_to_contact_count: 2
wrong_market_rows: 0
unrelated_email_domain_rows: 0
rows_with_no_contact_value: 0
malformed_contact_rows: 0
fake_decision_maker_rows: 0
do_not_contact_rows: 0
ready_without_specific_pitch_reason: 0
questionable_ready_contact_rows: 0
technical_debug_text_found: 0
api_key_text_found: 0
```

Failure reason is still volume/yield only:

- Sales Action rows below target: `2 < 8`
- Ready rows below target: `2 < 4`

### Live UI QA

- Backend restarted and health checked: `http://127.0.0.1:8000/health` returned OK.
- React frontend restarted and health checked: `http://127.0.0.1:5173` returned HTTP 200.
- Browser QA loaded the React dashboard against the live backend.
- Backend online indicator was visible.
- Dashboard, Find Leads, and Export navigation were visible.
- `Failed to fetch`: not present.
- Browser console error count: `0`.

### Known Limitations

- Phase 4 improves contact-route trust and memory reuse safety; it does not increase discovery volume.
- Latest acceptance still fails because only `2` Sales Action rows are available in the scored export. The next phase should focus on turning fresh rechecks and better discovery into enough rows per 25-request run.

## 2026-05-17 - Goal Recovery Phase 1: Strong Lead Acceptance Harness

### Why

The app needs to be judged by the business outcome: whether a bounded run produces strong, contactable automation-agency prospects. Passing unit tests is not enough. Phase 1 adds a hard acceptance harness that scores Sales Action exports against the target standard.

### Files Changed

- `scripts/strong_lead_acceptance.py`
- `tests/test_strong_lead_acceptance.py`
- `WORKLOG.md`

### What Changed

- Added a standalone acceptance scorer for Sales Action exports.
- Added optional bounded live mode that can run a controlled Brave-backed smoke before scoring.
- The scorer checks:
  - Sales Action row count
  - Ready-to-contact count
  - wrong-market rows
  - unrelated email-domain rows
  - rows with no contact value
  - malformed contact values
  - fake decision-maker names
  - `Do not contact` rows leaking into Sales Action
  - Ready rows without a specific automation/pitch reason
  - questionable Ready rows
  - technical/debug text leaks
  - API key text leaks
  - Brave request cap when provided

### Acceptance Standard

Default PASS requires:

- Sales Action rows exported: `>= 8`
- Ready to contact rows: `>= 4`
- Brave requests used: `<= 25` when a live run is scored
- zero wrong-market rows
- zero malformed contact rows
- zero fake decision-makers
- zero Ready rows without a specific automation reason
- zero secrets or technical/debug text

Default STRONG PASS requires:

- Sales Action rows exported: `>= 10`
- Ready to contact rows: `>= 6`
- all critical-quality checks clean

### Current Real Export Score

Command:

```text
.\.venv\Scripts\python.exe scripts\strong_lead_acceptance.py --export exports\action_records_run_68_2026-05-17.csv
```

Result:

```text
status: FAIL
sales_action_rows_exported: 2
ready_to_contact_count: 2
wrong_market_rows: 0
unrelated_email_domain_rows: 0
rows_with_no_contact_value: 0
malformed_contact_rows: 0
fake_decision_maker_rows: 0
do_not_contact_rows: 0
ready_without_specific_pitch_reason: 0
technical_debug_text_found: 0
api_key_text_found: 0
```

Failure reason:

- Sales Action rows below target: `2 < 8`
- Ready rows below target: `2 < 4`

Interpretation:

- Current data cleanliness is acceptable for this export.
- The current bottleneck is lead yield, not export corruption.
- Phase 2 should focus on discovery yield per 25 Brave requests.

### Tests Added

- Good Sales Action rows pass the acceptance harness.
- Bad market, bad email, fake decision-maker, and missing pitch reason fail.
- Export-file scoring does not expose API keys.

### Test Results

Focused tests:

```text
.\.venv\Scripts\python.exe -m pytest tests\test_strong_lead_acceptance.py -q
Result: 3 passed
```

Main integration script:

```text
.\.venv\Scripts\python.exe test_system.py
Result: passed
```

Full pytest:

```text
.\.venv\Scripts\python.exe -m pytest -q
Result: passed
```

React dashboard E2E:

```text
npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Follow-Up

- Phase 2 must improve discovery yield so a 25-request run produces at least 8 Sales Action rows and at least 4 Ready rows.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-18 - Local DB/Search Cleanup

### What Changed

- Checked local app server listeners and confirmed only one backend and one frontend were active.
- Preserved the latest run and all records from the last 48 hours.
- Removed older search/run/database junk created before the cleanup cutoff.
- Removed old export files from the `exports/` folder.
- Created a full SQLite backup before deleting anything.

### Backup

```text
data/backups/sales_agent_before_cleanup_20260517_192921.db
```

### Cleanup Scope

- Cleanup cutoff: `2026-05-15T19:29:21+00:00`
- Latest preserved run: `94` (`United States / Los Angeles`, status `completed`)
- Active running run found during cleanup: `none`
- Old export files removed: `106`
- File deletion errors: `0`

### Database Counts After Cleanup

```text
research_runs: 53
search_tasks: 957
research_run_items: 120
api_usage: 546
leads: 194
visited_domains: 202
lead_evidence: 1481
exports: 41
activity_logs: 8792
```

### Removed Counts

```text
research_runs: 41
search_tasks: 1362
research_run_items: 166
api_usage: 77
leads: 87
visited_domains: 78
lead_evidence: 442
exports: 8
activity_logs: 7397
```

### Verification

- Backend health returned OK: `http://127.0.0.1:8000/health`
- React frontend HTML loaded: `http://127.0.0.1:5173/`
- React dashboard rendered in the browser after cleanup.
- Visible `Failed to fetch` state: `no`
- Browser console errors: `0`
- Remaining listeners:
  - Backend: `127.0.0.1:8000`
  - Frontend: `127.0.0.1:5173`

## 2026-05-18 - React Numeric Input Edit Fix

### What Changed

- Fixed the Find Leads numeric limit inputs so deleting the current value no longer immediately restores `1`.
- The fields now allow a temporary empty edit state while the operator types.
- Safe positive defaults are applied only on blur or when starting the run.
- Updated the React E2E smoke test to verify `Target Leads` can be cleared and changed to `50`, and `Max Brave Requests` can be cleared and changed to `100`.

### Files Affected

- `frontend/src/pages/FindLeads.jsx`
- `frontend/tests/e2e.mjs`

### Verification

- `npm.cmd run build`: passed
- `npm.cmd run test:e2e`: passed
- Live React check on `http://127.0.0.1:5173`: `Target Leads` cleared to empty, accepted `50`; `Max Brave Requests` cleared to empty, accepted `100`; no `Failed to fetch`.
- React frontend restarted on `http://127.0.0.1:5173`
- Backend still running on `http://127.0.0.1:8000`

## 2026-05-18 - Curated Recent New York Search Output

### What Changed

- Curated the pasted recent New York search rows into a usable operator action file.
- Corrected obvious bad company names from SEO/page-title extraction.
- Removed fake or junk decision-maker names.
- Split clean/reviewable records from rows that should not be used for outreach.

### Files Created

- `exports/curated_recent_new_york_sales_rows_2026-05-18.csv`
- `exports/curated_recent_new_york_excluded_rows_2026-05-18.csv`

### Result

- Clean action rows: `15`
- Ready to contact rows: `8`
- Review before contact rows: `7`
- Excluded rows: `5`

### Notable Corrections

- `NBC` on `ryanserhant.com` -> `SERHANT.`
- `Bhsusa` -> `Brown Harris Stevens`
- `MLS` on `nobleblackandpartners.com` -> `Noble Black & Partners`
- `MLS` on `kwnyc.com` -> `Keller Williams NYC`
- `Union Street Media` on `christiesrealestategroup.com` -> `Christie's International Real Estate Group`
- Removed junk decision makers such as `Fastest Growth Declared`, `Indian Creek`, `Executive Officer`, and `Posted On October`.

### Verification

- Both curated CSV files were parsed successfully with Python `csv.DictReader`.

## 2026-05-24 - React Export UI Usability Upgrade

### What Changed

- Reworked the React Export page into a clearer 3-step workflow:
  - choose export file type
  - choose record scope
  - preview before generating
- Added visible export type cards for:
  - Sales Action CSV
  - Sales Action DOCX
  - Internal Debug CSV
- Replaced the dropdown-first export flow with plain-English option cards and explanations.
- Added a stronger preview panel with:
  - selected run
  - records checked
  - records to export
  - records skipped
  - deliverable email count
  - already-contacted skip count
  - old-record and already-exported inclusion status
- Added skip-reason breakdown so the operator can see why records are excluded.
- Kept `Only export Not Contacted leads` as the recommended safety default.
- Disabled selected-record export from this page until selected row IDs are passed from Review, preventing a confusing no-op.

### Files Affected

- `frontend/src/pages/Export.jsx`
- `frontend/src/styles.css`
- `frontend/tests/e2e.mjs`

### Verification

- `npm.cmd run build`: passed
- `npm.cmd run test:e2e`: passed
- Live browser check on `http://127.0.0.1:5173/Export`: export page rendered, no visible `Failed to fetch`, no console errors.
- Backend health returned OK on `http://127.0.0.1:8000/health`.
- React frontend restarted and is serving the latest built assets.

## 2026-05-24 - Full Code + Live UI QA After Export Changes

### What Was Tested

- Backend health and React frontend availability.
- Full backend smoke/regression suite.
- Full pytest suite.
- React production build.
- React E2E dashboard smoke test.
- Live UI click-through against the real running FastAPI backend and React frontend.
- Static scan for obvious frontend placeholders, technical labels, secret/API-key leakage, and dead UI text.

### Results

- Backend health: passed.
- React frontend HTML: passed.
- `test_system.py`: passed using bundled Python plus project `.venv\Lib\site-packages`.
- `pytest -q`: passed using bundled Python plus project `.venv\Lib\site-packages`.
- `npm.cmd run build`: passed.
- `npm.cmd run test:e2e`: passed.
- Live UI QA: passed.
- Browser console errors during live UI QA: `0`.
- Visible `Failed to fetch`: `0`.

### Live UI QA Coverage

- Dashboard loaded.
- Find Leads loaded.
- Review Leads loaded.
- Pipeline loaded.
- Export loaded.
- Runs loaded.
- Memory loaded.
- Settings loaded.
- Health Report loaded.
- Find Leads numeric fields allowed clearing and typing `50` / `100`.
- Country/city dependency was checked for India -> Mumbai and United States -> New York City.
- Export file type cards were clicked.
- Export scope cards were clicked.
- `Only export Not Contacted leads` toggle was checked and unchecked.
- `Refresh Preview` worked.
- Export preview displayed records-to-export, skipped records, skip-reason area, and export action buttons.
- Responsive checks passed at `1280px` and `1024px`.

### Known Environment Issue

- The local `.venv\Scripts\python.exe` command still points to a missing base Python install:
  `C:\Users\Pratik\AppData\Local\Programs\Python\Python312\python.exe`.
- `py` and `python` are not available in PATH on this machine.
- Code tests were still executed successfully through Codex bundled Python with project site-packages, but the PC-local venv should be recreated with `scripts\recreate_venv.ps1` after installing Python 3.12 or adding Python to PATH.

## 2026-05-17 - Lean 100% Lead-Quality Scope

### Purpose

Replace the broad 35-country readiness direction with the lean operator plan: make the app reliable for the real outreach markets first, especially UAE, India, US, and UK, with Canada/Australia as optional secondary markets. The focus is clean Sales Action rows, strict export gates, useful market-specific discovery phrasing, and the weekly solo-operator workflow.

### What Changed

- Removed the cross-country certification harness from the active codebase:
  - deleted `scripts/multi_country_live_acceptance.py`
  - deleted `tests/CROSS_COUNTRY_QA_PLAN.md`
  - deleted `tests/test_multi_country_live_acceptance.py`
- Kept the useful strict acceptance scorer behavior in `scripts/strong_lead_acceptance.py`:
  - confirmed bad email rows are hard failures
  - bad-email row counts are included in the QA summary
- Tightened focused market discovery language:
  - `app/agents/query_planning_agent.py`
  - `app/agents/country_research_planner.py`
  - `scripts/provider_smoke_test.py`
- Added/verified market-specific query coverage for:
  - UAE/Dubai
  - India/Mumbai/Gurgaon/Bangalore/Hyderabad-style phrasing
  - US/New York/Miami/Los Angeles-style phrasing
  - UK/London estate-agency/new-homes phrasing
  - Canada/Toronto optional phrasing
  - Australia/Sydney optional phrasing
- Fixed the smoke/query planner so non-UAE tests no longer start with Dubai-specific fallback queries.
- Set the export-preview API default to weekly-operator behavior:
  - `only_not_contacted = true`
  - frontend Export page already defaults to `Only export Not Contacted leads`

### Tests Added/Updated

- `tests/test_discovery_yield.py`
  - verifies India smoke planning uses India-specific language, not Dubai fallback
  - verifies US/UK smoke planning uses localized market terms
  - verifies Canada/Australia query profiles exist
- `tests/test_email_verification_service.py`
  - verifies Sales Action export excludes confirmed-bad-email rows when no fallback contact exists
- `tests/test_backend_api.py`
  - verifies export preview defaults to `only_not_contacted`

### Test Results

Focused backend tests:

```text
tests/test_discovery_yield.py
tests/test_email_verification_service.py
tests/test_result_quality.py
tests/test_backend_api.py
tests/test_export_flow.py
passed
```

Main backend checks:

```text
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest -q
passed
```

Frontend checks:

```text
npm.cmd run build
npm.cmd run test:e2e
passed
```

### Live UI QA

- React frontend loaded at `http://127.0.0.1:5173`.
- Browser console error count: `0`.
- No `Failed to fetch` state appeared.
- No API key or secret text appeared in the visible UI.
- Find Leads loaded the current-run workflow and result table.
- Country selector changed city options correctly:
  - India showed Mumbai and Gurgaon.
  - United Kingdom showed London.
- Export page defaults were verified:
  - export scope: `Export this run only`
  - `Only export Not Contacted leads`: checked

### Live Brave QA Status

Live market acceptance runs were not executed in this pass because Brave daily usage was already capped:

```text
requests_used_today: 100
last_api_status: daily_limit_reached
last_api_error: Brave daily request limit reached.
```

Run the lean live QA commands after the Brave daily limit resets.

### Known Limitations

- This work intentionally does not build a global certification system or dashboard.
- Live proof across UAE/India/US/UK still needs to be run after the Brave daily cap resets.
- Query profiles improve market fit, but real lead quality still depends on live search results, duplicate memory, and current website data.

## 2026-05-17 - Lean Plan Completion + Live Market QA

### Purpose

Finish the lean 100% lead-quality plan instead of stopping at partial implementation. The operator explicitly approved higher same-day Brave usage, so the local caps were raised and the live market acceptance matrix was run against real Brave-backed data.

### Budget/Limit Change

Updated local Brave limits in `.env` and documented defaults in `.env.example`:

```text
BRAVE_SEARCH_MONTHLY_BUDGET_USD=100
BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT=20000
BRAVE_SEARCH_MONTHLY_SOFT_LIMIT=15000
BRAVE_SEARCH_MONTHLY_HARD_STOP=20000
BRAVE_SEARCH_MAX_REQUESTS_PER_RUN=250
BRAVE_SEARCH_MAX_REQUESTS_PER_DAY=2000
```

Verification after change:

```text
per_day_limit: 2000
per_run_limit: 250
monthly_budget_usd: 100.0
run_start_blocked: False
```

### Code Changes

- `scripts/strong_lead_acceptance.py`
  - fixed the acceptance threshold mismatch so `--target-leads 5` is scored as a 5-row target.
  - default strong-pass threshold now aligns with the lean live QA plan: target rows plus at least 2 Ready rows.
- `.env`
  - raised local Brave caps.
- `.env.example`
  - updated non-secret Brave cap defaults.

### Full Automated Test Results

Backend:

```text
.\.venv\Scripts\python.exe test_system.py
passed

.\.venv\Scripts\python.exe -m pytest -q
passed
```

Frontend:

```text
npm.cmd run build
passed

npm.cmd run test:e2e
passed
```

### Live Acceptance QA Results

All required lean-plan markets passed with live Brave-backed data. Optional Canada/Australia markets were also run after the required markets passed.

| Market | Run | Status | Brave Requests | Cost | Rows | Ready | Review | Critical Failures |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Dubai, UAE | 83 | STRONG PASS | 14 | $0.070 | 5 | 5 | 0 | 0 |
| Mumbai, India | 79 | STRONG PASS | 9 | $0.045 | 5 | 3 | 2 | 0 |
| Gurgaon, India | 80 | STRONG PASS | 9 | $0.045 | 5 | 5 | 0 | 0 |
| New York, US | 81 | STRONG PASS | 11 | $0.055 | 5 | 5 | 0 | 0 |
| London, UK | 82 | STRONG PASS | 8 | $0.040 | 5 | 5 | 0 | 0 |
| Toronto, Canada | 84 | STRONG PASS | 8 | $0.040 | 5 | 4 | 1 | 0 |
| Sydney, Australia | 85 | STRONG PASS | 8 | $0.040 | 5 | 3 | 2 | 0 |

Critical failure checks were zero in every live run:

- wrong-market rows
- company/domain mismatch rows
- unrelated email-domain rows
- confirmed bad email rows
- rows with no contact value
- malformed contact rows
- fake decision-maker rows
- do-not-contact rows
- Ready rows without a specific pitch reason
- questionable Ready contact rows
- technical/debug text
- API key text

Latest Brave usage after the live matrix:

```text
requests_used_today: 181
estimated_cost_today: $0.905
per_day_limit: 2000
run_start_blocked: False
```

### UI QA

React app checked at `http://127.0.0.1:5173/` after the live runs:

- page loaded successfully
- browser console error count: `0`
- no `Failed to fetch`
- no API key text visible
- Export page scope: `Export this run only`
- `Only export Not Contacted leads`: checked

### Completion Status

The lean Phase 1-5 checklist is now implemented and live-proven for the target markets in the plan:

- Phase 1 hard export quality gates: complete
- Phase 2 focused market query profiles: complete
- Phase 3 outreach readiness scoring: complete
- Phase 4 live market QA: complete for required markets and optional Canada/Australia
- Phase 5 weekly operator workflow defaults: complete

Remaining operator-only work:

- manual outreach and reply logging are intentionally not automated.
- actual response/bounce rate can only be measured after the operator contacts leads and logs outcomes in Pipeline.

## 2026-05-18 - Interrupted 10-Country Brave Batch Status

### Context

The operator requested a broader live Brave run: 10 countries, up to 100 Brave requests each, maximum leads. The batch was interrupted by the operator before all 10 markets completed. After the interruption, Codex inspected running processes, stopped the leftover Qatar live-search process, fixed the discovered Brave country-code issue, restarted the app, and verified app health.

### Safety / Process Status

- A leftover live Qatar acceptance process was still running after interruption.
- Stopped the leftover `scripts/strong_lead_acceptance.py --live --country Qatar --city Doha` process.
- Marked run `93` as `stopped_by_user` with an interruption note.
- Backend and React frontend were restarted cleanly.

Current app:

```text
Frontend: http://127.0.0.1:5173
Backend:  http://127.0.0.1:8000
Backend health: {"status":"ok","mode":"local"}
```

### Live Batch Results

Completed Sales Action exports from the interrupted batch:

| Run | Market | Status | Brave Requests | Candidates | New Leads | Verified | Sales Action Rows | Ready | Review | Critical Export Issues |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 86 | Dubai, UAE | completed | 33 | 60 | 2 | 11 | 10 | 10 | 0 | 0 |
| 87 | Mumbai, India | completed | 22 | 60 | 8 | 12 | 10 | 8 | 2 | 0 |
| 88 | New York, US | completed | 20 | 60 | 22 | 13 | 6 | 6 | 0 | 0 |
| 89 | London, UK | completed | 18 | 60 | 11 | 15 | 10 | 9 | 1 | 0 |
| 90 | Toronto, Canada | completed | 17 | 60 | 12 | 13 | 8 | 6 | 2 | 1 scorer warning |
| 91 | Sydney, Australia | completed | 16 | 60 | 15 | 13 | 7 | 5 | 2 | 0 |
| 92 | Singapore | completed | 34 | 2 | 2 | 2 | 0 | 0 | 0 | no export |
| 93 | Doha, Qatar | stopped_by_user | 34 | 0 | 0 | 0 | 0 | 0 | 0 | interrupted |

Totals from completed exported markets:

```text
Countries with Sales Action exports: 6
Sales Action rows exported: 51
Ready to contact rows: 44
Review before contact rows: 7
Critical bad email/contact/debug/key leak issues: 0
Brave requests used in interrupted batch: 194
Approx batch cost: $0.97
```

### Issue Found

Singapore and Qatar hit Brave HTTP 422 errors because the connector sent unsupported Brave country parameters (`SG` and `QA`). Brave accepts only a limited enum of country codes. The localized query text was fine; the country parameter was the problem.

### Fix Applied

Updated `app/connectors/smart_web_search_connector.py`:

- Singapore now uses localized query text without sending unsupported `SG` to Brave.
- Qatar now uses localized query text without sending unsupported `QA` to Brave.

Added test in `tests/test_smart_web_research.py`:

- `test_unsupported_brave_country_codes_are_not_sent`

Focused tests passed:

```text
.\.venv\Scripts\python.exe -m pytest tests\test_smart_web_research.py tests\test_usage_and_budget_limits.py -q
19 passed
```

Post-fix live verification:

```text
Query: Singapore real estate developer contact official website
Brave result count: 3
First result: https://esingaporeproperty.sg/pages/singapore-property-developers/
Last Brave API status: success
Last HTTP status: 200
```

Current Brave usage after verification:

```text
requests_used_today: 376
estimated_cost_today: $1.88
run_start_blocked: false
remaining_daily_request_allowance: 1624
```

### Honest Status

- The app is running and healthy.
- The core UAE/India/US/UK/Canada/Australia lead-output flow is working.
- The 10-country batch was not fully completed because it was interrupted.
- A real bug was found for unsupported Brave country parameters and fixed.
- Singapore should be rerun after the fix if the operator wants the full 10-country matrix completed.
- Saudi Arabia and South Africa were not reached before interruption.

## 2026-05-17 - Cross-Country Readiness QA Harness

### Why

Dubai/UAE output is now the most proven path, but the app must not be treated as globally ready until non-Dubai countries are tested with the same strict Sales Action quality rules.

### What Changed

- Added `tests/CROSS_COUNTRY_QA_PLAN.md` with the cross-country quality standard, default 10-market QA set, pass/fail definitions, and browser QA checklist.
- Added `scripts/multi_country_live_acceptance.py` to run bounded live acceptance QA across 10 countries/cities:
  - United Arab Emirates / Dubai
  - India / Mumbai
  - United States / New York
  - United Kingdom / London
  - Canada / Toronto
  - Australia / Sydney
  - Singapore / Singapore
  - Qatar / Doha
  - Saudi Arabia / Riyadh
  - Malaysia / Kuala Lumpur
- Updated `scripts/strong_lead_acceptance.py` so live acceptance thresholds can be scaled for small per-market runs.
- Tightened the strict acceptance scorer so confirmed bad email rows are a hard Sales Action failure, even if the selected contact method is not email.
- Improved live failure reporting so provider budget exhaustion is shown as the exact failure reason instead of a generic no-export message.
- Added `tests/test_multi_country_live_acceptance.py` for default market coverage, market parsing, scaled thresholds, failure capture, secret redaction, report writing, and bad-email rejection.

### Files Affected

- `tests/CROSS_COUNTRY_QA_PLAN.md`
- `scripts/multi_country_live_acceptance.py`
- `scripts/strong_lead_acceptance.py`
- `tests/test_multi_country_live_acceptance.py`

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_multi_country_live_acceptance.py tests\test_strong_lead_acceptance.py -q
Result: 11 passed

.\.venv\Scripts\python.exe scripts\multi_country_live_acceptance.py --dry-run --json
Result: 10 markets, max 80 Brave requests, estimated max cost $0.40

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: 313 passed

npm.cmd run build
Result: passed

npm.cmd run test:e2e
Result: passed
```

### Live UI QA

Browser QA was performed against the live React frontend at `http://127.0.0.1:5173`.

- Dashboard loaded with no browser console errors.
- Find Leads opened with the four-step workflow.
- Country/city selector was exercised for 10 non-Dubai markets:
  - India -> Mumbai/Pune/Delhi NCR/etc.
  - United States -> New York City/Manhattan/Los Angeles/etc.
  - United Kingdom -> London/Manchester/Birmingham/etc.
  - Canada -> Toronto/Vancouver/Montreal/etc.
  - Australia -> Sydney/Melbourne/Brisbane/etc.
  - Singapore -> Singapore/Orchard/Marina Bay/etc.
  - Qatar -> Doha/The Pearl/Lusail/etc.
  - Saudi Arabia -> Riyadh/Jeddah/Dammam/etc.
  - Malaysia -> Kuala Lumpur/Johor Bahru/Penang/etc.
  - France -> Paris/Nice/Cannes/etc.
- City options changed correctly after each country change.
- Browser console error count: `0`.
- QA screenshot saved: `.tmp/cross_country_find_leads_qa.png`.

### Live 10-Country QA Attempt

Command run:

```text
.\.venv\Scripts\python.exe scripts\multi_country_live_acceptance.py --max-requests-per-market 5 --target-leads-per-market 2 --max-runtime-seconds-per-market 300
```

Result:

- Status: `FAIL`
- Markets tested: `10`
- Markets clean: `0`
- Brave requests used: `0`
- Estimated cost: `$0.00`
- JSON report: `exports/multi_country_live_acceptance_20260517_205853.json`
- CSV report: `exports/multi_country_live_acceptance_20260517_205853.csv`

Exact reason:

- Brave daily request limit was already reached before the 10-country live run.
- Current usage summary showed `requests_used_today = 100`, `estimated_cost_today = 0.5`, and `last_api_status = daily_limit_reached`.
- The app correctly blocked all new Brave calls and did not spend additional credits.

After improving failure reporting, a second low-cap run was made:

```text
.\.venv\Scripts\python.exe scripts\multi_country_live_acceptance.py --max-requests-per-market 1 --target-leads-per-market 1 --max-runtime-seconds-per-market 60
```

Result:

- Status: `FAIL`
- Markets tested: `10`
- Brave requests used: `0`
- Exact per-market failure: `provider request budget is exhausted`
- JSON report: `exports/multi_country_live_acceptance_20260517_205929.json`
- CSV report: `exports/multi_country_live_acceptance_20260517_205929.csv`

### Known Limitations

- Cross-country live quality is not yet proven because the daily Brave limit blocked all 10 live market searches.
- The harness is ready to run after the daily limit resets or after the operator intentionally increases the daily limit.
- No provider limits were bypassed. No API key was printed. No live search was faked.

### Next Command After Daily Reset

```text
.\.venv\Scripts\python.exe scripts\multi_country_live_acceptance.py --max-requests-per-market 5 --target-leads-per-market 2 --max-runtime-seconds-per-market 300
```

## 2026-05-17 - Strong Lead Phase 3: Official Website + Brand Identity Resolver

### What Changed

- Hardened shared company-name cleanup so more SEO keyword phrases are treated as generic:
  - `Property for sale`
  - `Off plan`
  - `Offplan Dubai`
  - `UAE Offplan`
  - `Buy/Off Plan Property`
  - navigation-style names such as `Navigation Home Real Estate`
- Improved domain-derived brand casing so common market acronyms render as `UAE`, `USA`, `UK`, `DXB`, `NYC`, etc. instead of title-cased forms such as `Uae`.
- Updated the Smart Web search candidate name builder to use the same shared company-name cleanup before saving a candidate, so search-result SEO titles such as `Buy Property In UAE` do not become the candidate business name when the domain gives a better brand.
- Tightened Sales Action row readiness so old high-confidence database rows with still-generic company names are downgraded to `Review before contact` and receive the plain-English note `Verify company name before outreach.`

### Why

Phase 2 improved discovery yield, but strong lead output still depends on trustworthy company identity. SEO titles such as `Uae Offplan`, `Offplan Dubai`, and `Buy Property In UAE` make outreach look spammy and can hide the real brand. This phase makes the identity layer stricter before rows reach the Sales Action workflow.

### Files Changed

- `app/services/lead_validation_service.py`
- `app/services/export_service.py`
- `app/connectors/smart_web_search_connector.py`
- `tests/test_result_quality.py`
- `tests/test_smart_web_research.py`

### Tests Added

- Old/stale high-confidence generic company names remain `Review before contact` and show a company-name verification note.
- Smart Web search result titles fall back to domain brand names for SEO-title cases such as:
  - `Buy Property In UAE | Official Website` + `leaddevelopment.ae` -> `Lead Development`
  - `Top New York Real Estate Agents` + `nobleblackandpartners.com` -> `Noble Black & Partners`

### Test Results

- Focused backend tests: `52 passed`
- `.\.venv\Scripts\python.exe test_system.py`: passed
- `.\.venv\Scripts\python.exe -m pytest -q`: passed
- `npm.cmd run build`: passed
- `npm.cmd run test:e2e`: passed

### Live UI QA

- Backend health checked live: `http://127.0.0.1:8000/health` returned OK.
- React frontend checked live: `http://127.0.0.1:5173` returned HTTP 200.
- Browser QA loaded the React dashboard against the live backend.
- Dashboard, Find Leads, Review Leads, and Export navigation labels were present.
- Find Leads opened the real operator workflow and showed current Run ID `69`.
- Browser console error count: `0`.
- `Failed to fetch` was not visible.
- A new live Brave run was not started from browser automation because the browser automation clipboard limitation prevented safely editing numeric run limits. This avoided accidentally starting a larger 20-request run. Existing live Run `69` remained visible for UI/backend continuity.
- Backend and React frontend were restarted after the code change.
- Post-restart browser check confirmed:
  - backend online indicator visible
  - dashboard visible
  - latest run panel visible
  - `Failed to fetch`: not present
  - browser console error count: `0`

### Known Limitations

- Existing database rows with generic names can still display the best available domain-derived label if no stronger logo/footer/schema signal has been captured yet. They now require review instead of being promoted to `Ready to contact`.
- This phase did not change Brave discovery volume, contact extraction, or export format.

## 2026-05-17 - Goal Recovery Phase 2: Discovery Yield Engine

### Why

Phase 1 proved the current output quality checks work, but the latest real export only produced `2` Sales Action rows. The bottleneck was discovery yield: searches could stop after too few Brave queries, and low-yield searches did not pivot aggressively enough before the run budget was exhausted.

### What Changed

- Added more lead-capture-intent UAE query templates:
  - `register interest`
  - `request callback`
  - `book a viewing`
  - `new launch`
  - `payment plan`
  - official-site queries with portal exclusions
- Updated the one-shot search path so it does not stop after one or two raw-candidate-heavy queries. Deep runs now require a minimum amount of query diversity before the candidate cap can end discovery.
- Updated the autonomous background runner to add smart expansion tasks when a query returns many raw results but too few useful records.
- Moved anti-portal official-site expansion queries earlier so the first expansion tasks are useful inside a tight Brave request budget.
- Expanded the provider smoke query plan so a controlled `25` request test has enough diverse query candidates available.
- Fixed live-QA issues found while testing Phase 2:
  - Find Leads no longer shows previous-run rows while a new run is being created.
  - React run monitor now shows actual Brave requests used and estimated spend, not a stale form cap after reload.
  - SQLite connections now use WAL mode and a busy timeout.
  - Domain/query memory reads no longer repeatedly trigger schema initialization during active background runs, reducing `database is locked` errors.

### Files Affected

- `app/agents/query_planning_agent.py`
- `app/agents/search_agent.py`
- `app/services/autonomous_research_runner.py`
- `app/core/database.py`
- `app/main.py`
- `frontend/src/pages/FindLeads.jsx`
- `scripts/provider_smoke_test.py`
- `tests/test_discovery_yield.py`
- `tests/test_execution_flow.py`

### Tests Added

- SearchAgent keeps query diversity before candidate cap.
- Query planner front-loads lead-capture terms for UAE.
- Provider smoke query plan can use a larger request budget.
- Autonomous runner pivots after low-yield raw results using anti-portal official-site queries.

### Test Results

- `.\.venv\Scripts\python.exe test_system.py` passed.
- `.\.venv\Scripts\python.exe -m pytest -q` passed.
- `npm.cmd run test:e2e` passed.
- React production build passed.

### Live UI QA

Live React + FastAPI test was performed after restarting both servers.

- Frontend loaded at `http://127.0.0.1:5173`.
- Backend health returned OK at `http://127.0.0.1:8000/health`.
- Find Leads loaded the live four-step flow.
- A controlled Dubai/UAE run was started from the React UI:
  - Run ID: `69`
  - Target leads: `2`
  - Max Brave requests: `5`
  - Brave requests used: `1`
  - Estimated Brave cost: `$0.005`
  - Saved current-run records: `2`
  - Results shown on Find Leads page: `Offplan Dubai`, `OPR`
  - Browser console errors: `0`
- The run was stopped during QA after verifying current-run result saving and display.

### Phase 1 Acceptance Harness Check

The acceptance harness remains in place and still correctly identifies the main gap: output quality is cleaner than before, but yield is not yet at the final goal. Phase 2 improves discovery mechanics, but the app still has to prove consistent `8-12` Sales Action rows from a `25` request run in later phases.

### Known Limitations

- The live UI QA was intentionally small to avoid spending unnecessary Brave requests.
- The controlled UI run produced current-run rows, but it did not prove final acceptance volume.
- Existing memory still heavily influences Dubai searches. The next phase should improve official identity/contact freshness for known records and then run a larger controlled acceptance test.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-17 - Round 4 Fix 1: Bad Email Removal + WhatsApp URL Cleanup

### Why

The latest Sales Action export exposed two concrete data-corruption issues:

- `Uae Offplan` showed `Email Status = Bad` while WhatsApp was the selected contact method.
- Its WhatsApp field contained two URLs jammed into one value:
  `https://wa.me/... https://uae-offplan.com`

Confirmed-bad emails should not appear in sales-facing rows, and WhatsApp contact fields must contain exactly one clean contact URL.

### Files Changed

- `app/services/lead_validation_service.py`
- `app/agents/contact_discovery_agent.py`
- `app/services/email_verification_service.py`
- `app/services/export_service.py`
- `app/core/database.py`
- `tests/test_email_verification_service.py`
- `tests/test_result_quality.py`
- `WORKLOG.md`

### What Changed

- Added `normalize_whatsapp_url()`:
  - extracts the first valid `wa.me` or `api.whatsapp.com` URL,
  - strips appended homepage URLs and free-text payloads,
  - drops WhatsApp `text=` payloads from sales-facing contact URLs,
  - normalizes `wa.me` links to `https://wa.me/[digits]`.
- Contact discovery now stores cleaned WhatsApp links instead of raw anchor values.
- Contact-path selection now normalizes WhatsApp before choosing it as the best path.
- Sales Action output now cleans WhatsApp values before writing `Contact Details`.
- Confirmed-bad email statuses now remove the email from contact objects:
  - `undeliverable`
  - `invalid_syntax`
  - `no_mx`
- Sales-facing exports now treat confirmed-bad emails as dropped:
  - no bad email value appears,
  - `Email Status` becomes `Not Checked` when there is no usable email,
  - alternate contact paths such as WhatsApp/phone/form can still be used.
- Database startup now cleans old memory rows:
  - clears `public_email` for confirmed-bad email rows,
  - resets email confidence and intent,
  - recalculates `best_contact_path` / `contact_path` away from the dead email,
  - normalizes stored WhatsApp fields including `whatsapp_url`, `whatsapp_link`, `best_contact_path`, and `contact_path`.

### Tests Added / Updated

- Confirmed-bad email is removed from contact objects.
- Existing confirmed-bad email is cleared from saved leads on DB initialization.
- Existing malformed WhatsApp URLs are cleaned on DB initialization.
- Malformed WhatsApp link with appended homepage URL normalizes to one `wa.me` URL.
- Sales Action `Contact Details` no longer contains appended homepage URLs.
- Bad-email fallback test now expects `Email Status = Not Checked`, not `Bad`, after the bad email is dropped.

### Test Results

```text
.\.venv\Scripts\python.exe -m pytest tests\test_email_verification_service.py tests\test_result_quality.py -q
Result: passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Local Data Cleanup Verification

After running DB initialization against the local database, the prior `uae-offplan.com` row now has:

- `public_email`: blank
- `email_verification_status`: `no_mx`
- `email_confidence_score`: `0`
- `email_contact_intent`: `weak_contact`
- `whatsapp_url`: `https://wa.me/971524474422`
- `best_contact_path`: `https://wa.me/971524474422`
- `best_contact_path_type`: `whatsapp`

Sales Action row builder now outputs:

- Contact Method: `WhatsApp`
- Contact Details: `https://wa.me/971524474422`
- Email Status: `Not Checked`

### Known Follow-Up

- Round 4 Fix 3 remains: reused/stale records must not receive `Ready to contact` unless their contact path is fresh and clean.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-17 - Round 4 Fix 2: Stale Memory Rows Blocked From Sales Action Export

### Why

The latest Sales Action export included stale reused memory rows and one `Do not contact` row. Sales Action is a call-list export, so it should only include currently usable records. Stale memory can remain visible in internal diagnostics, but it should not be exported as an action row until contact details are rechecked.

### Files Changed

- `app/services/export_service.py`
- `app/agents/export_agent.py`
- `tests/test_result_quality.py`
- `tests/test_export_flow.py`
- `WORKLOG.md`

### What Changed

- Added a Sales Action freshness guard for reused existing records.
- Reused memory records older than the Sales Action freshness window are now blocked from Sales Action export until rechecked.
- Sales Action rows now hard-exclude `do_not_contact`, `save_for_later`, rejected, archived, duplicate, and `do_not_export` records.
- `ExportAgent.export_sales_action()` now applies the same Sales Action blocker before writing a CSV/DOCX file.
- Internal research/diagnostic exports remain available for stale or blocked records.

### Local Data Check

- `uae-offplan.com`: detected as `existing_record_reused`, stale, and now produces `0` Sales Action rows.
- `off-planproperties.ae`: detected as not eligible for the Sales Action call list and now produces `0` Sales Action rows.

### Tests Added

- Stale reused records are excluded from Sales Action export.
- `do_not_contact` records are excluded from Sales Action export.
- `ExportAgent.export_sales_action()` blocks stale reused cooldown records before writing a call-list file.

### Test Results

Focused tests:

```text
.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_export_flow.py -q
Result: 46 passed
```

Main integration script:

```text
.\.venv\Scripts\python.exe test_system.py
Result: passed
```

Full pytest:

```text
.\.venv\Scripts\python.exe -m pytest -q
Result: passed
```

React dashboard E2E:

```text
npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Follow-Up

- Round 4 Fix 3 remains: reused/stale records must not receive `Ready to contact` unless their contact path is fresh and clean.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-17 - Round 4 Fix 3: Reused Records Cannot Be Ready Without Fresh Clean Contact

### Why

Stale or cooldown-reused records should not carry a `Ready to contact` label unless their selected contact path is fresh and clean. The `Ready` label should mean the operator can use that contact route now, not that old memory data looked good in a previous run.

### Files Changed

- `app/services/export_service.py`
- `tests/test_result_quality.py`
- `frontend/src/main.jsx`
- `frontend/tests/e2e.mjs`
- `WORKLOG.md`

### What Changed

- Reused records that need contact recheck now show `Review before contact` in user-facing tables instead of `Ready to contact`.
- Stale reused records now get the plain-English note: `Existing saved record reused. Recheck contact details before outreach.`
- Reused records with malformed stored WhatsApp/contact values are review-only and excluded from Sales Action export.
- Sales Action export still blocks stale/malformed reused records until rechecked.
- React now syncs the selected run to the latest backend run when a newer run exists, preventing Export from staying stuck on an older localStorage run after live/backend smoke runs.

### Local Data Check

- `uae-offplan.com`: `existing_record_reused`, stale, now shows `Review before contact`, and produces `0` Sales Action rows.
- `off-planproperties.ae`: remains not eligible for Sales Action and produces `0` Sales Action rows.

### Live Brave Smoke Result

Bounded provider smoke:

- Run ID: `68`
- Brave requests used: `3`
- Estimated cost: `$0.015`
- Raw results returned: `15`
- New records created: `3`
- Duplicate records merged: `3`
- Rejected records: `0`
- Usable records produced: `2`
- Sales Action export: `exports/action_records_run_68_2026-05-17.csv`
- Internal diagnostics: `exports/provider_smoke_diagnostics_run_68_2026-05-17.csv`
- Exported rows:
  - `MERED` - Ready to contact - Email - `office@mered.ae` - Email Status `Unverifiable`
  - `Radisson Blu` - Ready to contact - Email - `info@bnw.ae` - Email Status `Unverifiable`

### Live Public Source Smoke Result

- PropertyFinder/Bayut UAE check: `4` public portal seed records found.
  - Samples: `Emaar Properties`, `Binghatti Developers`, `Sobha Realty`, `Aldar Properties PJSC`
- 99acres/MagicBricks India check: `8` public portal seed records found.
  - Samples: `Lodha Developers Limited`, `Godrej Properties`, `Kalpataru Ltd`, `Hiranandani Group`, `Runwal Group`
- Meta Ad Library check for `Emaar Properties` completed safely.
  - Active ads found: `False`
  - Check URL recorded for manual verification.

### UI QA

- Dashboard, Find Leads, Review, Export, and Health Report loaded in the React UI without `Failed to fetch`.
- Browser console error count: `0`.
- Dashboard updated to latest run `68` and showed Brave Today as `44 requests - $0.22` after API load.
- Export page now selects latest run `68` in a fresh browser tab instead of stale localStorage run `62`.

### Test Results

Focused tests:

```text
.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_export_flow.py -q
Result: 48 passed
```

Main integration script:

```text
.\.venv\Scripts\python.exe test_system.py
Result: passed
```

Full pytest:

```text
.\.venv\Scripts\python.exe -m pytest -q
Result: passed
```

React dashboard E2E:

```text
npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Current Server State

- Backend health checked: `http://127.0.0.1:8000`
- React frontend rebuilt, restarted, and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Fix 1: Real Brand-Name Extraction

### What Changed

- Reworked company-name extraction so the verifier no longer trusts SEO-heavy `<title>` text first.
- New extraction priority:
  1. Logo image alt text.
  2. Footer copyright line such as `© 2026 Company Name`.
  3. `About Company Name` headings.
  4. Open Graph `og:site_name`.
  5. Schema.org organization name.
  6. Cleaned page title only as a late fallback.
  7. Domain fallback with manual review when no reliable brand source exists.
- Hardened generic keyword-name detection for names like:
  - `Buy Property In UAE`
  - `Off Plan Property in Dubai`
  - `Property in UAE`
  - `Offplan Dubai`
  - concatenated domain phrases like `buyoffplanproperty`
- Preserved real brand casing from logo/footer/About sources when available.
- Kept domain fallback behavior for known cases like `leaddevelopment.ae`, so generic `Lead` still becomes `Lead Development`.
- Added plain-English sales review note when company-name confidence is low:
  - `Verify company name before outreach.`
- Low-confidence keyword-derived names now keep the lead out of `Ready to contact` and require manual review.

### Files Affected

- `app/services/lead_validation_service.py`
- `app/services/export_service.py`
- `tests/test_result_quality.py`

### Tests Added

- Logo alt text beats SEO title and generic OG title.
- Footer copyright brand beats SEO title.
- `About Company` heading beats SEO title.
- `og:site_name` beats SEO title.
- Keyword phrase names are generic and low-confidence.
- Low company-name confidence adds a human-facing review note in the Sales Action row.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py -q
Result: 20 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Limitations

- This fix only handles brand-name extraction and review flagging.
- Decision-maker junk filtering, email verification reliability, cross-domain email dropping, developer/brokerage classification, and audit-driven pitch readiness are intentionally not changed yet.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Full Backend, Frontend, and Live Source QA Pass

### Why

The operator asked for a full QA pass across backend, React frontend, UI flow, Brave live search, Meta Ad Library check, and every configured public portal source path.

### Files Changed

- `app/main.py`
- `frontend/src/api.js`
- `frontend/src/pages/FindLeads.jsx`
- `frontend/src/pages/HealthReport.jsx`
- `WORKLOG.md`

### Bugs Found And Fixed

1. Health Report tables were using the Sales Action export column set for health sections.
   - Fixed Lead Status Counts, Discovery Channel Performance, and Recent Errors to use explicit health-report columns.
   - Result: Health Report no longer shows sales columns such as `Why This Is A Good Lead` inside diagnostic sections.

2. Find Leads could look empty after a run even when `/runs/{run_id}/results` had saved records.
   - Root cause: the endpoint returned full nested records by default, making the UI wait on a large payload while showing the empty state.
   - Fixed `/runs/{run_id}/results` to omit nested records by default and added `include_records=false` in the React API client.
   - Added a loading skeleton in Find Leads while current-run results are loading.
   - Result: current-run rows display after loading instead of a false `No records to show` state.

### Automated Test Results

- `.\.venv\Scripts\python.exe test_system.py`: PASS
- `.\.venv\Scripts\python.exe -m pytest -q`: PASS (`262` tests)
- `npm.cmd run test:e2e`: PASS
- Backend health: `200`
- React frontend health: `200`

### Live Browser UI QA

Checked the live React app against the live FastAPI backend:

- Dashboard loaded with real backend data and no `Failed to fetch`.
- Find Leads created a real run from the UI: Run ID `62`.
- Run monitor updated from the backend job state.
- Run ID `62` was stopped safely after bounded QA.
- Results from Run ID `62` loaded on the Find Leads page after the loading-state fix.
- Health Report loaded without the wrong Sales Action table columns.
- Browser console errors: `0`.
- No API key or full secret value appeared in the UI snapshots.

### Live Brave Provider Smoke

Command:

```text
.\.venv\Scripts\python.exe scripts\provider_smoke_test.py
```

Result:

- Status: PASS
- Run ID: `61`
- Brave requests used: `5`
- Estimated cost: `$0.025`
- Raw results returned: `25`
- New records created: `5`
- Duplicate records merged: `6`
- Rejected records: `1`
- Usable Sales Action rows produced: `3`
- Sales Action export: `exports\action_records_run_61_2026-05-16.csv`
- Internal diagnostics: `exports\provider_smoke_diagnostics_run_61_2026-05-16.csv`
- API key handling: masked only, no full key printed.

### Live Public Source Checks

Command:

```text
.\.venv\Scripts\python.exe scripts\live_source_smoke.py
```

Result:

- Status: PASS
- UAE / Dubai portal group returned PropertyFinder records.
- India / Mumbai portal group returned MagicBricks records.
- Meta Ad Library check executed safely for `Emaar Properties / AE`; no active ads were detected and no login/bypass was attempted.

Individual configured portal source check:

- PropertyFinder: `4` live seed records, sample: Emaar Properties, Binghatti Developers, Sobha Realty.
- Bayut: `0` records in this bounded pass.
- 99acres: `0` records in this bounded pass.
- MagicBricks: `5` live seed records, sample: Lodha Developers Limited, Godrej Properties, Kalpataru Ltd.

### Live UI Run 62 Summary

- Run created from React Find Leads page.
- Status after QA stop: `stopped_by_user`
- Items processed: `3`
- Items skipped: `3`
- Existing records updated: `3`
- Existing records reused: `1`
- Duplicates skipped: `1`
- Rows visible in current-run table after fix: `4`
- Example rows: Omniyat Properties, Offplan Dubai, OPR, Off Plan Properties.

### Known Limitations / Follow-Up

- Find Leads current-run results still take several seconds because row generation still builds plain-English sales summaries from full lead records. It no longer falsely shows empty, but backend row generation can be optimized further.
- Bayut and 99acres loaded safely but returned zero records in this bounded portal pass. PropertyFinder and MagicBricks returned usable public seed records.
- Meta Ad Library is best-effort only. If public access is blocked or no visible ad cards render, the app records no active-ad signal and does not bypass access controls.
- The live UI run intentionally used bounded QA and was stopped early to avoid wasting Brave/API budget.

## 2026-05-16 - Round 3 Fix 1/2: Email Unverifiable Status + Ready-To-Contact Recalibration

### Why

Live exports were showing `Unknown - error` for real company emails when SMTP checks failed from the local network. This made good leads look broken. Ready-to-contact was also too strict because it required both a confirmed audit gap and contact confidence that the local network often cannot prove through SMTP.

### Files Changed

- `app/services/email_verification_service.py`
- `app/services/export_service.py`
- `app/agents/export_agent.py`
- `app/services/lead_yield_report_service.py`
- `tests/test_email_verification_service.py`
- `tests/test_result_quality.py`
- `WORKLOG.md`

### What Changed

- Added `unverifiable` email status for SMTP refused, timeout, or safe error cases where syntax is valid and MX exists.
- Mapped old `unknown_smtp_refused`, `timeout`, and `error` values to the plain-English label `Unverifiable`.
- Added plain note: `Domain valid, accepts mail - deliverability not confirmed from this network.`
- Kept truly bad email states as blocking/demotion states:
  - `invalid_syntax`
  - `no_mx`
  - `undeliverable`
- Changed contact trust so same-domain unverifiable emails are usable and honest, not treated as bad.
- Recalibrated `Ready to contact`:
  - Still requires a clean usable contact path.
  - Still blocks `Needs review` / `Not a fit` target match.
  - Still blocks weak, rejected, archived, duplicate, or do-not-export rows.
  - Now allows `Ready to contact` when a trusted same-domain email is deliverable or unverifiable, even without a concrete audit gap.
  - Phone/form/WhatsApp-only leads still need a concrete automation/audit gap before being marked `Ready to contact`.
- Updated final export quality and yield report export-ready logic to use the same email-or-audit-gap rule.

### Tests Added / Updated

- SMTP disabled with valid MX returns `unverifiable`.
- SMTP timeout returns `unverifiable`, not `Unknown - timeout`.
- SMTP refusal returns `unverifiable`, not `unknown_smtp_refused`.
- Saved contact verification normalizes legacy timeout-style results to `unverifiable`.
- Sales Action row shows `Unverifiable` and can be `Ready to contact` for same-domain valid-MX email.
- Final export quality allows same-domain unverifiable email without requiring a concrete audit gap.

### Test Results

- `.\.venv\Scripts\python.exe -m pytest tests\test_email_verification_service.py tests\test_result_quality.py -q`: PASS
- `.\.venv\Scripts\python.exe test_system.py`: PASS
- `.\.venv\Scripts\python.exe -m pytest -q`: PASS
- `npm.cmd run test:e2e`: PASS

### Known Follow-Up

- Fix 3 remains: decision-maker junk filtering for page-furniture phrases such as `Business Card Howard` and non-person labels like `SG Strategy`.
- Fix 4 remains: stricter developer-vs-agency evidence so agencies are not mislabeled as developers.

## 2026-05-16 - Round 3 Fix 3: Decision-Maker Junk Guard Tightening

### Why

Live Sales Action rows still risked exporting fake decision-maker names from page chrome and section labels, such as `Business Card Howard` and `SG Strategy`. Blank decision-maker fields are preferable to fake names because fake names damage trust in the export.

### Files Changed

- `app/services/decision_maker_extractor.py`
- `tests/test_decision_maker_extractor.py`
- `WORKLOG.md`

### What Changed

- Expanded the decision-maker blocklist for page-furniture phrases:
  - `business card`
  - `contact us`
  - `our team`
  - `meet the team`
  - `get in touch`
  - `find us`
  - `find an office`
  - `head office`
  - `leadership team`
  - `our people`
  - `team members`
  - `view profile`
  - `see profile`
- Expanded common-noun rejection for non-person tokens:
  - `business`
  - `card`
  - `strategy`
  - `group`
  - `office`
  - `team`
  - `people`
  - `profile`
  - `leadership`
  - `listing`
  - `listings`
- Preserved the all-caps initialism guard so labels like `SG Strategy` and `JP Office` are rejected instead of being treated as human names.
- Added regression tests proving page furniture and initialism/common-noun names are dropped.
- Clean human names such as `Sandip Jaiswal`, `Demitri Askinadze`, `George Georgalli`, `David Conway`, and similar 2-3 word capitalized names remain valid when found with a real executive title.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_decision_maker_extractor.py -q
Result: 11 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

### Known Follow-Up

- Round 3 Fix 4 remains: tighten developer-vs-agency evidence so agencies are not mislabeled as developers.

## 2026-05-16 - Round 3 Fix 4: Developer vs Agency Evidence Tightening

### Why

Live rows could still over-label agency/listing-style real estate sites as `Real estate developer` when pages contained off-plan, project, handover, completion, or developer-marketplace wording. This creates the wrong pitch angle. Developers, estate agencies, brokerages, and project marketers should all remain discoverable, but the label must match the evidence.

### Files Changed

- `app/services/lead_validation_service.py`
- `app/services/export_service.py`
- `tests/test_result_quality.py`
- `test_system.py`
- `WORKLOG.md`

### What Changed

- Added a new `Estate agency` business entity type.
- Added explicit estate-agency evidence terms:
  - `estate agents`
  - `lettings`
  - `sales and lettings`
  - `property management`
  - `our agents`
  - `property agents`
  - `real estate agents`
- Developer classification now requires stronger builder or owned-project evidence.
- Generic project/listing/handover/completion wording is no longer enough when it appears in an agency/listing inventory context.
- `Real estate developer` now requires developer identity plus owner/builder evidence, or explicit owner language such as:
  - `our projects`
  - `our developments`
  - `we develop`
  - `we build`
  - `master developer`
  - `built by us`
  - `developed by us`
- Regular estate agencies and sales/lettings firms are now labeled `Estate agency`, not `Real estate developer`.
- Target matching now treats:
  - `Estate agency` as `Good adjacent fit` for developer / premium-brokerage mixed runs.
  - `Estate agency` as `Exact fit` only when the target explicitly asks for estate agency / real estate agency / lettings.
- Sales Action copy now has a plain-English line for `Estate agency`.
- Mock live acceptance fixture was updated to include explicit owned-project evidence for the mock developer row instead of relying on loose developer wording.

### Tests Added / Updated

- Benham/Reeves-style sales-and-lettings page becomes `Estate agency`, not developer.
- Developer claim with no owned-project evidence is not enough for `Real estate developer`.
- Listing inventory with handover/completion/project wording is not developer without owner evidence.
- Galliard-style developer with owned developments remains `Real estate developer / Exact fit`.
- Existing individual-agent classification remains intact after adding estate-agency terms.

### Test Results

```text
.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py -q
Result: 33 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Live Brave Search QA

Command:

```text
.\.venv\Scripts\python.exe scripts\provider_smoke_test.py
```

Result:

- Status: `PASS`
- Run ID: `65`
- Brave requests used: `5`
- Estimated cost: `$0.025`
- Raw results returned: `25`
- Saved records reused: `1`
- New records created: `5`
- Duplicate records merged: `5`
- Rejected records: `0`
- Usable Sales Action rows exported: `2`
- Sales Action export: `exports\action_records_run_65_2026-05-16.csv`
- Internal diagnostics: `exports\provider_smoke_diagnostics_run_65_2026-05-16.csv`

Exported rows:

| Company | Website | Entity Type | Target Match | Contact Method | Usefulness | Email Status |
| --- | --- | --- | --- | --- | --- | --- |
| MERED | `https://mered.ae` | Real estate developer | Exact fit | Email | Ready to contact | Unverifiable |
| Radisson Blu | `https://bnw.ae` | Premium brokerage | Exact fit | Email | Ready to contact | Unverifiable |

Classification QA from current code:

- Benham-style sales/lettings agency fixture -> `Estate agency / Good adjacent fit`
- Galliard-style owned developer fixture -> `Real estate developer / Exact fit`
- MH-style listing inventory fixture -> `Estate agency / Good adjacent fit`

### Known Limitations / Follow-Up

- Existing canonical records can still retain older labels until they are reprocessed with stronger current evidence. Run 65 showed `MH Real Estate` still stored as developer in memory, but it was not included in the Sales Action export.
- `bnw.ae` exported as `Radisson Blu / Premium brokerage`; this looks like a separate brand-name cleanup issue, not a developer-vs-agency label issue.
- The live run produced only 2 usable rows from 5 Brave requests. Improving consistent 5-10 row yield should focus on discovery/query expansion and duplicate-heavy memory behavior, not loosening classification.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Fix 2: Decision-Maker Junk Filtering

### What Changed

- Added a shared decision-maker sanity guard before extracted people are accepted.
- Rejects extracted names containing navigation, button, or page chrome text:
  - `Know More`
  - `Read More`
  - `Learn More`
  - `Contact`
  - `Home`
  - `About`
  - `Menu`
  - `Engineering`
  - `Services`
  - `Click Here`
  - `View All`
- Rejects names with industry or department nouns instead of human-name structure:
  - `Engineering`
  - `Services`
  - `Property`
  - `Properties`
  - `Developer`
  - `Development`
  - `Brokerage`
  - `Management`
  - `Marketing`
- Enforces human-name shape for extracted decision makers:
  - 2-3 capitalized words.
  - No repeated tokens.
  - No verbs or navigation words.
  - No title fragments left inside the name field.
- Strips title fragments from extracted names before saving:
  - `Mr. Paul Palmer Chief, CEO` now becomes name `Paul Palmer`, title `CEO`.
- Handles partial titles safely:
  - `Chief` remains `Chief` unless nearby evidence also says `CEO` or `Chief Executive Officer`.
  - If CEO context exists, `Chief` normalizes to `Chief Executive Officer`.
- Applied the guard to both decision-maker extraction paths:
  - Press/news extractor.
  - About/team/leadership parser.
- Export safety now blanks saved decision-maker names that still contain title fragments or junk tokens, so old bad rows do not leak into Sales Action exports.
- Fixed a parser bug discovered during this cleanup:
  - Contact-only decision-maker pages could reference `email`/`phone` before those variables were assigned after stricter filtering. That is now fixed.

### Files Affected

- `app/services/decision_maker_extractor.py`
- `app/services/decision_maker_service.py`
- `app/services/lead_validation_service.py`
- `tests/test_decision_maker_extractor.py`
- `tests/test_decision_maker_research.py`
- `tests/test_export_flow.py`

### Tests Added

- Junk button text like `Engineering Know More Rana` is rejected.
- Navigation/header text like `Home About Menu` is rejected.
- Title fragments are stripped from the name field.
- Clean names such as `Sandip Jaiswal` and `Demitri Askinadze` still pass.
- Partial `Chief` title is normalized only when CEO context is present.
- Sales Action export blanks title-fragment decision-maker names instead of exporting them.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_decision_maker_extractor.py tests\test_decision_maker_research.py -q
Result: 15 passed

.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_export_flow.py tests\test_execution_flow.py tests\test_decision_maker_extractor.py tests\test_decision_maker_research.py -q
Result: 53 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Limitations

- This fix only addresses decision-maker extraction and export guarding.
- Email verification reliability, cross-domain email dropping, developer/brokerage classification, and audit-driven pitch readiness are intentionally not changed yet.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Fix 3: Email Verification Reliability

### What Changed

- Hardened email verification persistence so a saved lead with `public_email` can no longer silently keep `email_verification_status = not_checked`.
- `record_contact_email_verification()` now:
  - detects missing or `not_checked` verification status when an email exists,
  - runs `EmailVerificationService.verify_sync()` using the existing 30-day evidence cache,
  - records explicit outcomes such as `mx_ok`, `timeout`, `unknown_smtp_refused`, `no_mx`, or `error`,
  - updates both `lead_evidence` and the lead row verification columns,
  - writes a safe `error` result instead of crashing or leaving the email as unchecked if verification persistence fails.
- Contact discovery error handling now gives failed email checks an explicit checked timestamp and `error` status instead of a blank checked time.
- Sales Action output now maps email verification outcomes plainly:
  - `deliverable` -> `Deliverable`
  - `mx_ok` -> `MX OK`
  - `risky_catchall` -> `Risky`
  - bad statuses -> `Bad`
  - timeout/refused/error -> explicit `Unknown - ...` wording
  - `not_checked` with an email -> `Unknown - not verified`
- `Not Checked` remains reserved for rows with no public email.
- Explicit risky verification outcomes now make email contact rows require review instead of being treated as fully ready.

### Files Affected

- `app/services/email_verification_service.py`
- `app/agents/contact_discovery_agent.py`
- `app/services/export_service.py`
- `tests/test_email_verification_service.py`

### Tests Added

- Saving a contact with an email and `not_checked` status triggers verification before persistence.
- Timeout verification results persist as `timeout` and do not remain `not_checked`.
- Sales Action rows with no email still show `Not Checked`.
- Sales Action rows with an email and unconfirmed verification show explicit unknown reason text.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_email_verification_service.py tests\test_execution_flow.py -q
Result: 24 passed

.\.venv\Scripts\python.exe -m pytest tests\test_email_verification_service.py tests\test_execution_flow.py tests\test_export_flow.py tests\test_result_quality.py tests\test_user_facing_output.py -q
Result: 56 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Limitations

- This fix makes email verification explicit and reliable in the save/export path.
- It does not yet drop cross-domain contact emails; that is intentionally left for Fix 4.
- Developer/brokerage classification and audit-driven pitch readiness remain later fixes.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Fix 4: Drop Cross-Domain Contact Emails

### What Changed

- Tightened contact discovery so `choose_best_business_email()` no longer accepts a generic email from a different domain just because it appears on the official site.
- Cross-domain emails are now treated as untrusted contact routes in Sales Action selection.
- Sales Action contact selection now:
  - drops cross-domain email as the primary contact method,
  - falls back to WhatsApp, valid phone, same-site contact form, inquiry form, or CRM form when available,
  - excludes the row when no verified fallback contact route exists.
- Rows with a cross-domain email and a usable fallback are forced to `Review before contact`, not `Ready to contact`.
- Simple sales export now also avoids showing cross-domain email as the primary contact method and blanks that email from the sales-facing `Email` column.
- Updated `test_system.py` to enforce the new behavior:
  - GRD-style `grdoffplan.com` + `info@ghaderiestate.com` is not exported as a normal Sales Action row.
  - Cross-domain emails such as `ghaderiestate.com` and government/non-company emails stay out of Sales Action output.

### Files Affected

- `app/services/lead_validation_service.py`
- `app/services/export_service.py`
- `tests/test_result_quality.py`
- `test_system.py`

### Tests Added / Updated

- Cross-domain email from an official page is rejected during email selection.
- Cross-domain email without a same-domain fallback is excluded from Sales Action export.
- Cross-domain email with fallback no longer appears as `Contact Method = Email`.
- Final export quality now treats cross-domain email-only records as untrusted.
- `test_system.py` now asserts GRD-style cross-domain email rows are excluded, not merely flagged.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_export_flow.py tests\test_user_facing_output.py tests\test_email_verification_service.py -q
Result: 48 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Limitations

- This fix only drops cross-domain contact emails and tightens export behavior around them.
- Developer vs. brokerage classification and audit-driven pitch angle/readiness are intentionally left for Fix 5 and Fix 6.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Fix 5: Stricter Developer vs Brokerage Classification

### What Changed

- Tightened business entity classification so `off plan`, `new launch`, `register interest`, and property-listing language no longer make a company a `Real estate developer` by themselves.
- Developer classification now requires builder/project-owner evidence such as:
  - `our projects`
  - `our developments`
  - `we develop`
  - `we build`
  - `construction progress`
  - `handover`
  - `master developer`
  - `master community`
  - `project portfolio`
- Added listing/portal and brokerage signal detection:
  - `properties for sale`
  - `search properties`
  - `property listings`
  - `buy off plan`
  - `properties from top developers`
  - `top developers`
  - brokerage/agency/consultant wording
- Added `Real estate company - needs review` as a non-exact-fit classification for real estate sites that are real but do not prove developer or premium brokerage identity.
- Institutional pages are explicitly kept as `Unknown / needs review` in the classifier so municipal/property-tax pages do not become generic real estate companies.
- Target match logic now treats `Real estate company - needs review` as `Needs review`, never `Exact fit`.
- Sales Action “Why This Is A Good Lead” now uses plain-English target-review wording for the new needs-review entity type.

### Files Affected

- `app/services/lead_validation_service.py`
- `app/services/export_service.py`
- `tests/test_result_quality.py`

### Tests Added

- Off-plan listing sites such as `buyoffplanproperty.com` do not classify as developers.
- Brokerage/consultancy terms are treated as brokerage/consultant, not developer, even when off-plan terms are present.
- Real developers still classify as `Real estate developer` when builder/owned-project evidence is present.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_export_flow.py tests\test_user_facing_output.py -q
Result: 37 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Limitations

- This fix tightens classification only.
- Audit-driven pitch/readiness remains Fix 6.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Fix 6: Audit-Driven Pitch Angle And Ready Labels

### What Changed

- Tightened `Ready to contact` so it requires a concrete audit or trigger finding, not just a generic pitch sentence.
- `automation_pain_signal()` no longer uses these as proof of readiness:
  - `pitch_angle`
  - generated `suggested_pitch_angle`
  - generic speed-to-lead pitch copy
  - canned phrases such as `respond to new buyer inquiries in under 60 seconds`, `qualify serious leads`, or `route them into booked appointments`
- Concrete signals that can qualify a record now include observed findings such as:
  - no visible appointment booking
  - no strong above-the-fold lead capture
  - no visible instant response/chat
  - basic forms/manual follow-up
  - phone contact hard to find
  - slow site
  - register-interest/new-launch/pre-launch/coming-soon/EOI trigger pages
  - appointment routing not clearly shown
- Sales Action `Why This Is A Good Lead` now adds `Automation opportunity` only when that concrete signal exists.
- Export-ready counts in the Lead Yield Report now use the same concrete-audit readiness rule instead of treating any pitch angle as enough.
- Operator-speed tests were updated so batch approval remains based on a real audit-style gap.

### Files Affected

- `app/services/export_service.py`
- `app/services/lead_yield_report_service.py`
- `tests/test_result_quality.py`
- `tests/test_phase15_operator_speed.py`

### Tests Added / Updated

- Generic pitch angle alone does not make a lead `Ready to contact`.
- Generic pitch-only rows do not get an `Automation opportunity` note.
- Final export quality rejects generic pitch-only records.
- A concrete audit gap can still make a strong record `Ready to contact`, even if the generated pitch text is generic.
- Batch approval fixture now uses a concrete visible booking/routing gap.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_export_flow.py tests\test_user_facing_output.py tests\test_phase15_operator_speed.py tests\test_cooldown_rules.py tests\test_cooldown_tiers.py -q
Result: 55 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Limitations

- This fix does not add new audit behavior; it only makes readiness/export logic depend on existing concrete audit and trigger outputs.
- Future live QA should verify that enough sites produce concrete audit gaps; if not, the audit agent should be improved rather than weakening readiness.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Improvement Plan V2 Phase 1: Email Deliverability Verification

### What Changed

- Added `EmailVerificationService` for public business email deliverability checks.
  - Syntax validation uses `email-validator` when installed, with a safe regex fallback in constrained environments.
  - MX lookup uses `dnspython` when installed.
  - SMTP mailbox probing uses `aiosmtplib` when installed and never sends an email.
  - Results are bounded by `EMAIL_VERIFICATION_TIMEOUT_SECONDS` and a max concurrent SMTP gate.
  - Recent verification results can be reused from `lead_evidence` for 30 days.
- Added lead persistence fields:
  - `email_verification_status`
  - `email_verification_checked_at`
  - `email_verification_notes`
  - `email_verification_mx_host`
  - `email_verification_smtp_code`
- Wired verification into contact discovery output and both lead-save paths:
  - Autonomous runner
  - Global lead hunter
  - `lead_evidence` audit rows with `field_name = email_verification`
- Updated scoring:
  - Deliverable email adds a small named contact-path bonus.
  - Bad email verification prevents that email from being treated as a trusted primary contact path.
  - If email is bad and no alternate path exists, contact scoring is capped.
- Updated Sales Action export:
  - Added plain-English `Email Status` column.
  - Bad emails are demoted behind WhatsApp, phone, contact form, inquiry form, or CRM form when available.
  - Internal research export keeps full verification status, MX host, SMTP code, and notes.
- Updated React UI:
  - Default final lead table includes `Email Status`.
  - Email status renders as a colored badge.
  - Export preview shows `Deliverable Emails`.
- Fixed a live QA issue discovered during this phase:
  - Deep runs were allowing 2 Brave requests per task, so a UI run configured for 5 Brave requests spent 10.
  - Runner now enforces 1 Brave request per task so the UI budget behaves as expected.

### Files Affected

- `app/services/email_verification_service.py`
- `app/agents/contact_discovery_agent.py`
- `app/services/autonomous_research_runner.py`
- `app/agents/global_lead_hunter_agent.py`
- `app/services/scoring_service.py`
- `app/services/export_service.py`
- `app/services/run_visibility_service.py`
- `app/core/database.py`
- `app/core/config.py`
- `app/models/global_research.py`
- `app/models/lead.py`
- `frontend/src/main.jsx`
- `.env.example`
- `requirements.txt`
- `tests/test_email_verification_service.py`
- `tests/test_execution_flow.py`

### Tests Added

- Email syntax validation returns `invalid_syntax`.
- MX success returns `mx_ok` when SMTP probing is disabled.
- Missing MX returns `no_mx`.
- SMTP timeout returns `timeout` safely.
- SMTP refusal returns `unknown_smtp_refused` safely.
- Catch-all style response is treated as `risky_catchall`.
- Recent cached verification result is reused.
- Bad email is demoted behind WhatsApp in Sales Action output.
- Sales Action export includes `Email Status`.
- Export preview counts deliverable emails.
- Runner passes `task_limit_override = 1` so one task cannot burn multiple Brave requests.

### Test Results

- Focused tests:
  - `tests/test_email_verification_service.py` and `tests/test_execution_flow.py`: `15 passed`
- Main integration:
  - `test_system.py passed`
- Full backend pytest:
  - `194 passed`
- React E2E smoke:
  - `npm run test:e2e` passed

### Live UI QA Result

- Built and opened the React dashboard against the live FastAPI backend.
- Verified Dashboard loads without `Failed to fetch`.
- Verified country change resets city options correctly.
- Verified the UI does not show `API key configured` or any key text.
- Verified source toggles and source summary render.
- Verified Export page shows `Deliverable Emails`.
- Started a tiny live UAE/Dubai run from React:
  - Run ID: `49`
  - Status: `completed`
  - Brave requests used: `5`
  - Estimated cost: `$0.025`
  - Result rows: `0` for this very small bounded run
  - Browser console errors: `0`
- Earlier live QA run `48` exposed the request-cap bug (`10` Brave requests used on a 5-request UI setting). That bug was fixed before the final live run.

### Limitations / Notes

- No new API key is needed for Phase 1.
- The current Codex desktop Python environment does not have `email-validator`, `dnspython`, or `aiosmtplib` installed yet, so the service uses safe fallbacks during this session. The packages are now listed in `requirements.txt`; recreating/installing the venv enables full MX and async SMTP behavior.
- Some mail servers reject SMTP mailbox checks from local/residential networks. Those are saved as `unknown_smtp_refused`, not treated as deliverable.
- The tiny live run produced no rows, so the live UI verified the new Email Status/preview surface but not a real-row green/yellow/red badge from live data.
- After QA, backend and React preview servers were restarted:
  - Backend: `http://127.0.0.1:8000`
  - React frontend: `http://127.0.0.1:5173`

The app has:
- FastAPI backend.
- Streamlit frontend.
- SQLite database.
- Local safety/compliance guard.
- Human-in-the-loop review flow.
- Global Lead Hunter workflow.
- Metered Brave Search API support for public discovery when configured.
- Brave usage accounting with daily, per-run, per-task, per-lead, monthly soft-limit, and monthly hard-stop controls.
- Website audit flow using public pages.
- Playwright Chromium installed and configured.
- CSV, JSON, Markdown, and DOCX export.
- Rejected-leads debug export.
- Test suite plus `test_system.py`.

Last verified local URLs:
- Frontend dashboard: `http://127.0.0.1:8501`
- FastAPI backend health: `http://127.0.0.1:8000/health`

The app is designed as a local, human-in-the-loop public business research and data-quality system. It must never become an auto-outreach bot or restricted-source scraper.

## Full System Context For New Developer / AI Handoff

### What This App Does

The app helps a real-estate automation agency find, verify, organize, review, and export high-ticket real estate business leads.

The ideal lead is a company such as:
- luxury real estate developer
- premium brokerage
- project marketing company
- property consultant handling high-value properties
- new launch/off-plan property company
- company with public inquiry/contact paths and weak visible lead-response systems

The system is quality-first. It is better to export 10 verified companies with clear contact paths and useful sales context than 500 random domains.

The app does four core jobs:
1. Plan/search public business sources for candidate companies.
2. Verify and enrich only public business information.
3. Score, tier, dedupe, and review leads.
4. Export fresh, clean, non-duplicated approved/candidate leads.

### Complete Feature Inventory

Public research setup:
- User selects country, state/region, city, area/locality, niche, target type, high-ticket mode, research depth, verified lead target, search limits, item limits, and runtime limits.
- The system can work from manual CSV/manual input or from the Global Lead Hunter public research workflow.
- Search/API-style connectors that need paid keys or platform permissions are templates/disabled until configured.
- Brave Search API can be enabled from `.env` as a metered, approved public search provider. Search results remain candidate URLs only and still go through official website verification, contact validation, quality gates, review, and export filtering.
- Brave API keys must stay in `.env`; keys must never be committed, logged, printed, exported, or hardcoded. The frontend does not display API key status or masked key values.

Global Lead Hunter:
- Converts target market inputs into multiple local-market search queries.
- Uses country-specific wording for USA, UK, India, UAE, and generic fallback countries.
- Prioritizes official company websites over directories, blogs, news pages, and listicles.
- Saves which query/source created each candidate.

Public website verification:
- Checks whether a candidate is likely an official company website.
- Rejects aggregator-only pages, articles, unrelated industries, dead websites, wrong-country/wrong-city pages, and weak identity pages.
- Produces `official_website_confidence_score`.

Contact discovery:
- Searches only public business pages such as homepage, footer, contact, about, team, leadership, sales, enquiry, register-interest, project, and public social links.
- Extracts public email, phone, WhatsApp, contact form, inquiry form, CRM form, company social links, and source URLs.
- Does not guess emails or use private/bought/leaked data.

Contact quality:
- Chooses the best contact path from actual extracted fields, not guessed page URLs.
- Keeps separate fields for email, phone, WhatsApp, contact form, inquiry form, CRM form, and best contact path.
- Prevents `/search`, homepage, newsletter, or generic URLs from being treated as phone/WhatsApp/email.

Company-name quality:
- Keeps `raw_company_title` for the original page/title text.
- Creates `clean_company_name` for exports and UI.
- Removes SEO suffixes and rejects generic titles, city names, navigation labels, and keyword-only names.

Decision-maker research:
- Stores decision-maker names/titles only when they are clearly published on official/public business pages.
- Rejects blog headings, slogans, dates, phone numbers, and random page content.
- Does not scrape LinkedIn personal profile content.

Social enrichment:
- Finds public company LinkedIn, Instagram, Facebook, X/Twitter, YouTube, and leadership/team pages.
- Stores public decision-maker profile candidates only when discovered from allowed public sources and with confidence metadata.
- Uncertain personal profile candidates require manual review and are not exported as verified.

Validation:
- Cross-checks company identity, official website, location, business category, contact path, and activity signals where possible.
- Produces validation status, confidence, source count, and notes.

Website audit:
- Reviews public lead journey: form, WhatsApp, phone visibility, booking, chat, CTA, project/listing pages, mobile/load issues, and lead-capture gaps.
- Generates human-readable website audit summary and lead-capture gap.

CEO-level account intelligence:
- Creates ICP Fit Score, lead tier, trigger evidence, account brief, offer match, sales strategy, discovery questions, likely objection, objection response, and confidence scores.
- Output is based on observed public evidence only.

Human review:
- User approves, rejects, edits, archives, marks do-not-export, requests more research, and reviews evidence/source notes.
- No export is treated as final without review/quality gates.

Persistent memory:
- Research runs, queries, domains, tasks, checkpoints, item states, scheduler state, exports, and lead lifecycle metadata are saved in SQLite.
- The system avoids repeating completed tasks, completed items, duplicate domains, unchanged old leads, and already-exported unchanged records.

Queue and scheduler:
- Search tasks are queued and rotated across cities, target types, and query templates.
- Scheduler sessions can run controlled long sessions, pause/resume/stop, and continue from checkpoints without repeating old work.

Clean exports:
- Default export is fresh/current-run only.
- Main exports exclude rejected, archived, duplicate child rows, do-not-export, old unchanged, weak, invalid, and already-exported unchanged leads.
- Simple sales export hides debug/internal fields.
- Sales Action export is the cleanest human-use sales file with only practical columns.
- Internal research export includes scores/evidence/debug details.
- CEO report DOCX summarizes priority accounts and account strategy.

Run analytics and memory visibility:
- Run Yield Report explains whether a run was productive, what worked, what failed, duplicate pressure, skip reasons, export-ready count, and recommended next action.
- Memory page shows researched domains, search/query/task history, export history, duplicate merges, skipped records, cooldowns, archive state, and do-not-export state.
- User can clear cooldowns, archive/unarchive records, mark do-not-export, remove do-not-export with confirmation, and inspect canonical lead memory without starting new research.

Testing:
- `test_system.py` is the broad functionality/regression test.
- `pytest` covers app modules and UI compilation/smoke-level checks.
- Tests use mocks/sample data where possible and do not depend on live internet.

### What This App Does Not Do

The app does not:
- send email, DMs, WhatsApp, forms, comments, follows, or connection requests
- scrape login-only pages
- scrape personal LinkedIn profiles
- use personal browser profiles, logged-in cookies, or private sessions
- bypass captcha, paywalls, rate limits, bot protection, or access controls
- guess private emails
- use leaked, breached, bought, or private contact databases
- collect sensitive personal information

All outreach messages generated by the system are drafts for manual review only.

### High-Level Architecture

Frontend:
- Streamlit dashboard in `app/ui/streamlit_app.py`
- Dark theme only
- Used by the operator to create plans, run sessions, review leads, inspect evidence, and export fresh leads

Backend:
- FastAPI app in `app/main.py`
- Local health/API layer
- Most logic currently runs through local services/agents used by Streamlit

Database:
- SQLite
- Schema/migrations handled in `app/core/database.py`
- Persistent memory is central to the app: runs, tasks, queries, domains, leads, exports, scheduler state, logs, evidence, and triggers

Automation/runtime:
- Controlled local runner in `app/services/autonomous_research_runner.py`
- Scheduler/session controller in `app/services/research_scheduler.py`
- Not a background daemon; it is controlled from the local app and checkpoints continuously

Safety:
- Central compliance layer in `app/core/security_guard.py`
- Connector metadata and source permissions in `app/core/permissions.py`
- Human confirmation before public website/search-style actions

### Main Frontend Tabs

`Sources`
- Entry point for manual sources and Global Lead Hunter.
- User can run manual imports or create a public research plan.
- Also shows disabled/future connector templates.

`Runs`
- Controlled research-run setup.
- User selects country/city/niche/target type, targets, query limits, item limits, runtime limits, high-ticket mode, and research depth.
- Can create a research plan, start a controlled run, monitor progress, pause/resume/stop, inspect queue tasks, retry/skip tasks, and adjust task priority.

`Scheduler`
- Long-run session control.
- Adds scheduler settings and session state on top of existing run/queue memory.
- Shows current verified count, target remaining, session progress, queue progress, duplicate skips, unchanged/exported skips, and failure count.
- Can start, pause, resume, or stop scheduler sessions.

`Leads`
- Main discovered lead table.
- Shows status, score, contact path, freshness/export status, and key fields.

`Intel`
- CEO-level account intelligence view.
- Shows Tier 1/Tier 2/needs-review/rejected groups.
- Displays account brief, evidence, triggers, offer match, sales strategy, and score breakdown.

`Social`
- Public company social/profile enrichment review.
- Shows company LinkedIn/Instagram/Facebook/X/YouTube and decision-maker candidate links only when public and compliant.
- User can approve/reject uncertain decision-maker profile candidates.

`Review`
- Human review tab.
- Groups leads by freshness and status:
  - new in this run
  - seen before
  - updated since export
  - already exported
  - needs manual review
  - ready for manual outreach
  - rejected
  - archived
  - do not export
- User can approve, reject, edit, archive, mark do-not-export, re-run audit/enrichment, and view evidence/source notes.

`Exports`
- Fresh-only export tab.
- Default export scope is `current_run_only`.
- Other scopes:
  - `never_exported_only`
  - `updated_since_last_export`
  - `selected_leads_only`
  - `all_approved_reexport` with explicit warning
- Export types:
  - sales action CSV
  - sales action DOCX
  - simple sales CSV
  - simple sales DOCX
  - internal research CSV
  - CEO report DOCX

`Memory`
- Memory/history visibility and control tab.
- Shows researched domains, search/task/query history, export history, duplicate merge history, and skipped records.
- Filters by run ID, country, city, status, exported/not exported, duplicate/merged, and cooldown.
- Actions:
  - view canonical lead
  - clear cooldown manually
  - archive record
  - unarchive record
  - mark do-not-export
  - remove do-not-export after confirmation

`Logs`
- Activity logs for source decisions, skips, errors, reviews, scoring, export decisions, and scheduler/runner events.

`Cfg`
- Connector settings and rate limits.

### Backend/Service Responsibilities

`app/core/database.py`
- Creates/migrates all SQLite tables.
- Owns lead persistence, dedupe, run lifecycle, query/domain memory, queue tasks, checkpoints, exports, scheduler state, evidence, triggers, reviews, and logs.
- Important helper areas:
  - research runs
  - search task queue
  - query memory
  - domain memory
  - run checkpoints
  - run item state
  - canonical duplicate merge
  - export selection
  - scheduler state

`app/core/security_guard.py`
- Enforces source permissions and safety checks.
- Blocks forbidden URLs/sources.
- Checks robots.txt where applicable.
- Requires confirmation before external/public source actions.

`app/services/autonomous_research_runner.py`
- Controlled queue runner.
- Processes queued search tasks using existing agents.
- Saves progress after tasks/items.
- Handles retries, timeouts, duplicate skips, partial saves, and run stop conditions.
- Uses dynamic effort levels so weak candidates do not consume deep research time.

`app/services/research_scheduler.py`
- Session-level scheduler controller.
- Does not add new data acquisition.
- Starts/resumes existing runs, applies per-session limits, calls the autonomous runner, updates scheduler state, and reports progress.

`app/services/lead_yield_report_service.py`
- Generates run productivity reports after/for research runs.
- Calculates task counts, reviewed items, candidates, created/updated records, duplicates, rejected/needs-review/approved/export-ready/exported counts, averages per task, best/worst task groups, timeout/failure counts, skip reasons, export skip reasons, interpretation, and recommended next action.
- Exports `run_yield_report_run_[run_id]_[date].csv` and `.md`.

`app/services/memory_service.py`
- Builds dashboard-ready memory/history snapshots from existing tables.
- Reads visited domains, search tasks, searched queries, exports, canonical merge metadata, and skipped run items.
- Provides narrow control actions for clearing cooldowns, archive/unarchive, and do-not-export state.

`app/services/export_service.py`
- Generates CSV, JSON, Markdown, DOCX, Sales Action exports, simple sales exports, and internal research exports.
- Sanitizes user-facing sales output.
- Removes internal technical failure wording from sales-facing exports.

`app/agents/export_agent.py`
- Applies final export quality gates.
- Selects explicit lead IDs through `get_leads_for_export(...)`.
- Marks exported leads and updates export lifecycle fields.
- Owns `export_sales_action(...)`, `export_simple_sales(...)`, `export_internal_research(...)`, and CEO report export coordination.

### Agents / Intelligence Modules And Why They Exist

There are 23 conceptual agents or intelligence modules. Some are implemented as agent files, and some are implemented as services because they are shared by the runner, UI, tests, and exports.

`QueryPlanningAgent`
- Purpose: turn a target country/city/niche/type into smart local-market search queries.
- Why needed: good research starts with query quality and market-specific wording.

`SearchAgent`
- Purpose: run safe public search/provider logic and return candidate URLs.
- Why needed: separates candidate discovery from verification; search results are not trusted as leads.

`CountryResearchPlanner`
- Purpose: create a diverse, queue-driven search plan across locations, target types, and query templates.
- Why needed: prevents repeating the same city/query and supports long-running country-level work.

`GlobalLeadHunterAgent`
- Purpose: orchestrate the goal-driven public lead research workflow from target inputs through search, verification, contact discovery, validation, scoring, and saving.
- Why needed: keeps the app focused on finding useful verified accounts instead of collecting random URLs.

`SourceDiscoveryAgent`
- Purpose: handle manual CSV/manual text/manual source ingestion.
- Why needed: allows user-provided or approved data without requiring web search.

`LeadCollectionAgent`
- Purpose: save basic lead candidates and merge duplicates.
- Why needed: normalizes business-level lead records from manual/import workflows.

`OfficialWebsiteVerificationAgent`
- Purpose: decide if a candidate URL is likely an official company website.
- Checks real estate relevance, company identity, location match, contact/about/project signals, aggregator/listicle/article detection, website confidence.
- Why needed: search results often contain blogs/directories/listicles; only official businesses should proceed.

`ContactDiscoveryAgent`
- Purpose: find compliant public business contact paths from official/public pages.
- Looks for same-domain emails, business phones, WhatsApp, contact forms, inquiry forms, CRM forms, social links.
- Why needed: a useful lead needs a legitimate public contact path.

`DecisionMakerAgent`
- Purpose: find public decision-maker names/titles only from official or clearly public business pages.
- Does not scrape personal profiles or private data.
- Why needed: leadership context can help research quality, but must be conservative.

`SocialEnrichmentAgent`
- Purpose: find public company social links and high-confidence public decision-maker profile candidates.
- Why needed: company social pages are useful source/context signals, but uncertain personal links require manual review.

`Security/Compliance Layer`
- Purpose: check source permissions, block forbidden collection, enforce confirmation prompts, protect against restricted-source behavior, and log compliance decisions.
- Why needed: every research action must stay public, business-relevant, permission-aware, and human-in-the-loop.

`MultiSourceValidationAgent`
- Purpose: validate company, website, category, location, contact data, and activity using multiple public signals where available.
- Why needed: reduces random/weak/export-bad leads.

`LeadQualityFilter`
- Purpose: strict pass/reject quality gate before a lead becomes review/export candidate.
- Why needed: prevents random websites from becoming hot leads.

`WebsiteAuditAgent` / `WebsiteAuditService`
- Purpose: inspect public website lead journey.
- Checks forms, WhatsApp, phone visibility, booking, chat, CTAs, project/listing signals, mobile/load issues, lead-capture gaps.
- Why needed: the agency sells lead-response/booking/automation improvements, so website gaps drive pitch angle.

`QualificationAgent` / `ScoringService`
- Purpose: calculate high-ticket lead score and score breakdown.
- Why needed: prioritizes leads by fit, contact quality, website confidence, relevance, location, validation, and gaps.

`PitchAngleAgent`
- Purpose: generate pain point, pitch angle, and suggested first message from observed evidence.
- Why needed: output must be useful for manual outreach, not just data collection.

`TriggerDetectionAgent`
- Purpose: identify "why now" reasons such as active project pages, new launches, many luxury listings, weak forms, no booking, WhatsApp without structured qualification, or multiple inquiry points without visible automation.
- Why needed: strong outreach needs a timely, evidence-backed reason.

`OfferMatchAgent`
- Purpose: match the account to the best agency offer such as 60-second lead response, buyer qualification, appointment booking, WhatsApp follow-up, CRM routing, missed-lead recovery, ad lead follow-up, or luxury project inquiry handling.
- Why needed: the output should tell the user what to offer, not just whom to contact.

`AccountBriefAgent`
- Purpose: summarize company, what they sell, target market, high-ticket evidence, current inquiry setup, likely business problem, best contact path, recommended angle, confidence, and next action.
- Why needed: gives a human operator fast account context before outreach.

`SalesStrategyAgent`
- Purpose: generate safe first message, follow-ups, discovery call opener, discovery questions, likely objection, and response.
- Why needed: converts research into practical manual sales preparation.

`AccountIntelligenceAgent` / `AccountIntelligenceService`
- Purpose: CEO-level account intelligence.
- Produces ICP Fit Score, trigger evidence, account brief, offer match, sales strategy, discovery questions, objections, confidence scores, lead tier.
- Why needed: turns a raw lead into a practical account strategy.

`HumanReviewAgent`
- Purpose: approve/reject/edit/needs-more-research.
- Why needed: exports are human-in-the-loop and should not blindly trust automation.

`ExportAgent`
- Purpose: final export selection and file generation.
- Why needed: enforces fresh-only/canonical-only/export-quality rules before output files are created.

`AutonomousResearchRunner`
- Purpose: process queued tasks with runtime limits, retries, cooldowns, checkpointing, item state, duplicate skipping, and pause/resume/stop behavior.
- Why needed: long sessions must be stable and resumable.

`ResearchScheduler`
- Purpose: manage controlled long-running sessions on top of existing runs, queues, checkpoints, dedupe, and export memory.
- Why needed: lets the app continue toward a target count without repeating completed or unchanged work.

`LeadYieldReportService`
- Purpose: measure whether a run produced usable output.
- Produces counts, averages, best/worst task groups, skip reasons, export skip reasons, interpretation, recommended action, and CSV/Markdown run yield exports.
- Why needed: the user needs to know whether a run worked, failed, produced too many duplicates, or had weak discovery.

`MemoryService`
- Purpose: expose existing research memory and lifecycle history to the UI.
- Shows researched domains, task/query history, exports, duplicate merges, skipped records, and supports clear-cooldown/archive/do-not-export actions.
- Why needed: long-running research is only trustworthy if the operator can see what was already done and control stale/cooldown/export-blocked records.

### Core Algorithms And Their Purpose

Query planning:
- Adapts search language by country/market.
- USA uses terms like realtor team, brokerage, new construction.
- UK uses estate agency, new builds, property developer.
- India uses property consultant, RERA, developer, luxury project.
- UAE uses off-plan, developer, property consultant, premium brokerage.
- Purpose: generate more relevant candidate URLs.

Country queue rotation:
- Creates `search_tasks` by rotating location, target type, and query template.
- Avoids repeated final queries through unique `(run_id, final_query)`.
- `get_next_search_task(run_id)` chooses pending/retry tasks while balancing recent city/target type.
- Purpose: prevent one-city/one-query loops and support long runs.

Task quality score:
- `verified_leads_found * 20 + leads_found * 5 - duplicate_count * 5 - rejected_count * 3 - timeout_count * 2`
- Purpose: identify productive vs weak search tasks.

Official website confidence:
- Scores signals like domain quality, title/brand match, real estate terms, location match, contact/about/project pages, company identity.
- Rejects aggregator/listicle/news/blog-only/unrelated/dead/wrong-location pages.
- Purpose: avoid random websites.

Contact path selection:
- Best contact priority:
  1. email
  2. WhatsApp
  3. phone
  4. contact form
  5. inquiry/register-interest form
  6. CRM form
  7. company social page
  8. weak generic URL
  9. none
- Strong paths: valid public business email, phone, WhatsApp, contact/inquiry/register-interest form.
- Medium paths: CRM form, company LinkedIn, sales office page.
- Weak paths: homepage, search page, newsletter subscription, generic page.
- Purpose: prevent weak pages from passing quality gates.

Email intent classification:
- `sales_contact`: sales@, enquiries@, inquiry@, leasing@, partnerships@
- `general_contact`: info@, contact@, hello@
- `media_pr_contact`: media@, press@, communications@, pr@
- `weak_contact`: none/unrelated
- Purpose: avoid treating PR emails as best sales path when better contact forms/phone/WhatsApp exist.

Phone validation:
- Uses `phonenumbers` where available.
- Rejects dates, prices, bedroom filters, property sizes, years, IDs, counters, decimals, and random number strings.
- Purpose: prevent garbage phone fields.

Company name cleanup:
- Preserves raw title in `raw_company_title`.
- Produces `clean_company_name`.
- Removes SEO suffixes after `|`, `-`, en dash, em dash, `:`, etc.
- Uses brand/domain clues to avoid wrong cutting.
- Rejects generic names like Home, Contact, Blog, Dubai, Luxury Real Estate, Real Estate Agents.
- Purpose: avoid exporting page titles/city names as companies.

Deduplication:
- Uses normalized domain, dedupe key, phone, email, and company-name similarity.
- Duplicate candidates merge into canonical lead.
- Duplicate child rows are excluded from exports.
- Purpose: prevent repeated companies from appearing as multiple leads.

Canonical merge recalculation:
- New stronger duplicate data is compared against existing canonical lead.
- Stronger fields are merged.
- Quality/readiness is recalculated.
- System-rejected leads can upgrade if new data fixes the issue.
- Manual rejected and `do_not_export` leads stay protected.
- Purpose: fix cases like Emaar/Nakheel/Meraas where a real company was previously system-rejected but later had verified contact data.

Manual rejection preservation:
- `manual_rejected`: user intentionally rejected. Never auto-upgrade.
- `system_rejected`: system rejected for quality issue. Can auto-upgrade if issue is fixed.
- `duplicate_merged`: child/merged candidate state.
- `do_not_export`: user blocked export. Never auto-upgrade.
- Purpose: respect user decisions while allowing better data to fix automated false negatives.

Dynamic effort control:
- Level 1: basic candidate check
- Level 2: core website/relevance/location verification
- Level 3: required business fields/contact path review
- Level 4: enhanced enrichment/review
- Level 5: account summary/safe first message
- Earlier phases also define audit/account depth up to Level 6.
- Weak candidates stop early.
- Strong candidates get deeper contact/audit/account work.
- Purpose: long runs spend effort where it matters.

Scoring:
- High-ticket score uses official website confidence, relevance, luxury/developer signals, location match, contact availability, lead-capture weakness, active projects/listings, validation sources.
- Caps:
  - audit failed/not started caps score
  - no contact path caps score
  - low official website confidence caps score
  - partial/low effort cannot become Tier 1
- Purpose: weak leads cannot become hot just because one signal is good.

ICP Fit Score:
- Scores company type, high-ticket positioning, activity, lead capture weakness, location quality, contact path, website quality, relevance to offer.
- Grades:
  - A+ 90-100
  - A 80-89
  - B 65-79
  - C 50-64
  - Reject below 50
- Purpose: prioritize accounts that match the agency's offer.

Trigger detection:
- Detects why-now reasons like new project pages, luxury listings, weak forms, no booking, no instant response, WhatsApp without qualification, multiple inquiry points without automation.
- Each trigger stores source/evidence/confidence.
- Purpose: create evidence-based outreach angles.

Evidence tracking:
- Important fields can have source URL, snippet, confidence, collected timestamp.
- Purpose: explain why a lead was included and support manual review.

Export quality check:
- Main export requires:
  - valid company name
  - valid official website
  - official confidence >= 60
  - real estate relevance >= 70
  - location match
  - strong/medium contact path
  - clear lead-capture gap/business reason
  - pitch angle
  - not duplicate
  - not rejected
  - not archived
  - not do_not_export
  - not manual/system rejected
- Purpose: keep exports clean and professional.

Fresh-only export algorithm:
- Default scope `current_run_only`.
- Skips old unchanged leads.
- Skips already exported unchanged leads.
- Includes updated-after-export leads only when meaningful data improved.
- Full re-export requires explicit `all_approved_reexport`.
- Purpose: avoid redundant output and repeated old data.

Scheduler/session algorithm:
- Scheduler state stores target count, session limits, skip rules, failure count, last run, and counts.
- Session starts/resumes a run, applies session limits, calls the autonomous runner, refreshes counts, and pauses/stops/marks target reached.
- Uses existing queue, checkpoint, duplicate, export, and run memory.
- Purpose: stable long-running sessions without repeating completed work.

Checkpoint/resume algorithm:
- Checkpoints save current task, last completed task, current item, last completed item, task counts, item counts, duplicate counts, created/updated counts, consecutive errors, last error summary, and timestamp.
- Resume loads the latest checkpoint, skips completed tasks/items, keeps previous stats, and continues from pending work.
- Purpose: closing the app or hitting an error should not lose progress or repeat completed work.

Retry/backoff algorithm:
- Failed tasks retry only up to `max_retries_per_task`.
- Repeated failures increase `consecutive_errors`.
- If consecutive errors hit the configured limit, the run pauses/stops safely.
- Purpose: one bad task/source should not crash the whole session.

Timeout algorithm:
- Task timeout, item timeout, page/domain timeout, and search/browser timeouts are handled as partial/failed states.
- Partial records keep useful safe data and are routed to manual review when appropriate.
- Purpose: slow/unavailable public sources should not block a long run.

Run-scoped export algorithm:
- Export code must receive explicit lead IDs from `get_leads_for_export(...)`.
- It must not use a broad "all approved leads" fetch.
- Purpose: prevents old/legacy data from mixing into a new run export.

User-facing wording cleanup:
- Simple exports and outreach drafts remove internal technical terms such as bot block, captcha, access control, scraping, blocked by security, and internal audit failed.
- Purpose: sales output should be professional and evidence-safe, while technical details stay in internal logs.

Sales Action export algorithm:
- Uses the same qualified lead selection and final export gates as the main export flow.
- Outputs only human-use fields:
  - company, website, location, business type, readiness, best contact method/value, email, phone, WhatsApp, contact page, company social links, why good, opportunity, message drafts, discovery questions, status, last researched.
- Uses `clean_company_name` only.
- Excludes rejected, archived, duplicate child, do-not-export, old unchanged exported, invalid phone, uncertain decision-maker, debug/internal/raw/error text.
- Contact Value is derived from the actual `best_contact_path_type`:
  - email -> email
  - WhatsApp -> WhatsApp URL/number
  - phone -> valid phone
  - contact_form -> contact/contact-us form URL
  - inquiry_form -> inquiry/register-interest/enquire URL
- Purpose: create a practical manual sales action file, not a developer/debug export.

Run Yield Report algorithm:
- Reads research runs, search tasks, searched queries, run item states, exports, and lead records.
- Calculates total tasks, completed/failed tasks, reviewed items, candidates, new/updated records, duplicates, rejected/needs-review/approved/export-ready/exported records, averages per task, top/worst city/target/query, timeouts/failures, skip reasons, and export skip reasons.
- Interprets output:
  - target reached
  - discovery weak
  - quality gates rejected most records
  - duplicate-heavy market
  - reliability needs review
- Purpose: answer "why did this run work/fail and what should I do next?"

Memory visibility algorithm:
- Reads existing memory tables only; it does not collect new data.
- Normalizes dashboard output from:
  - `visited_domains`
  - `search_tasks`
  - `searched_queries`
  - `exports`
  - canonical merge fields on `leads`
  - `research_run_items`
- Applies filters by run, country, city, status, export state, duplicate/merged state, and cooldown.
- Provides narrow manual actions:
  - clear domain/task/query cooldown
  - archive/unarchive lead
  - mark/remove do-not-export
- Purpose: make historical memory visible and controllable so the app stays non-redundant.

### Status And Lifecycle Glossary

Lead statuses:
- `new`: lead/candidate exists but has not completed review.
- `researched`: lead has passed some research stages.
- `needs_review`: useful candidate requiring human approval or verification.
- `approved`: user approved for export/manual outreach preparation.
- `rejected`: do not contact/export unless manually changed.
- `exported`: exported in a previous run/file.
- `save_for_later`: real but not ready enough for current outreach.
- `archived`: hidden from active workflow.
- `do_not_export`: user blocked export.

Review/manual statuses:
- Manual user rejection is protected and cannot be auto-upgraded by new duplicate data.
- System rejection can be recalculated when stronger duplicate data fixes the original issue.

Export statuses:
- `never_exported`: eligible if it passes export quality.
- `exported`: already exported.
- `updated_after_export`: exported before but meaningfully improved later.
- `do_not_export`: blocked.
- `archived`: hidden from active export flow.

Task statuses:
- `pending`, `running`, `completed`, `failed`, `skipped`, `paused`, `retry_pending`, `cooldown`.

Scheduler statuses:
- `disabled`, `ready`, `running`, `paused`, `target_reached`, `stopped_by_user`, `failure_limit_reached`.

Processing statuses:
- `complete`, `partial`, `rejected_early`, `skipped_duplicate`, `skipped_low_quality`, `needs_manual_review`, `failed`.

### Database Tables And Purpose

`leads`
- Canonical business lead records.
- Stores company identity, website, location, contact paths, validation, scores, tiers, pitch, social links, export lifecycle, canonical merge metadata, and review status.

`research_runs`
- One research run/session with target, location, niche, limits, status, and progress counters.

`search_tasks`
- Queue of planned search tasks by run.
- Tracks query, location, target type, priority, attempts, status, result stats, and quality score.

`searched_queries`
- Query memory.
- Prevents repeating same query in the same run and cools down low-quality queries.

`visited_domains`
- Domain memory.
- Prevents repeated domain processing, tracks rejected/cooldown/exported unchanged domains.

`research_run_checkpoints`
- Durable run checkpoint.
- Saves current/last task/item and progress counters.

`research_run_items`
- Per-candidate item state.
- Prevents repeated processing of completed/skipped/failed items in the same run.

`scheduler_state`
- Long-run scheduler config and status.
- Tracks target, sessions, last run, verified count, processed count, duplicate skips, unchanged/exported skips, failure count.

`exports`
- Export history.
- Tracks file path, scope, run ID, lead IDs, total exported, and whether previously exported leads were included.

`activity_logs`
- Operational logs for source decisions, skips, errors, exports, reviews, and scheduler/runner events.

`lead_evidence`
- Evidence records for key fields.

`lead_triggers`
- Trigger evidence and confidence.

`website_audits`, `qualification_scores`, `pitch_angles`, `review_status`, `lead_sources`
- Supporting audit, score, pitch, review, and source metadata tables.

### Run Lifecycle

1. User creates/selects run in `Runs`.
2. Country planner creates queued `search_tasks`.
3. User confirms and starts a run.
4. Runner picks next task.
5. Search returns candidate URLs.
6. Each candidate gets item key/domain normalization.
7. Completed/duplicate/unchanged/rejected domains are skipped early.
8. Official website verification runs.
9. Weak candidates stop early.
10. Strong candidates continue through contact discovery, validation, audit, scoring, pitch, account intelligence.
11. Lead is saved or merged into canonical record.
12. Checkpoints update after task/item/lead/duplicate/failure.
13. Run stops on target reached, task/item/runtime limits, no tasks, pause/stop, or repeated errors.

### Export Lifecycle

1. User chooses export scope in `Exports`.
2. `get_leads_for_export(...)` returns explicit lead candidates.
3. `ExportAgent` applies final quality check.
4. Export file is created.
5. Export row is recorded.
6. Exported leads get:
   - `export_status = exported`
   - `last_exported_at`
   - `last_export_id`
   - `export_count += 1`
   - `updated_since_last_export = false`
7. If a lead later improves, it becomes:
   - `export_status = updated_after_export`
   - `updated_since_last_export = true`

### Canonical Merge Lifecycle

When a duplicate candidate is found:
1. The system identifies the canonical lead.
2. Stronger data is merged into the canonical record.
3. Quality/readiness is recalculated.
4. If old rejection was system-generated and new data passes gates, lead upgrades to `needs_review`.
5. If old rejection was manual, it remains rejected and needs manual review.
6. If lead is `do_not_export`, it remains blocked.
7. Merge notes explain exactly what happened.
8. Main export includes only the canonical lead if it passes quality gates.

### Current Quality And Test Status

Latest verified commands:

```powershell
$env:PYTHONPATH='.\.venv\Lib\site-packages'
& 'C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' test_system.py
```

Result:

```text
test_system.py passed: scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
$env:PYTHONPATH='.\.venv\Lib\site-packages'
& 'C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m pytest --basetemp .pytest_tmp_run -p no:cacheprovider
```

Result:

```text
25 passed in 20.79s
```

Latest frontend/server status:
- The latest Memory/Sales Action/Yield updates did not start or restart frontend/backend.
- Last known local URLs remain `http://127.0.0.1:8501` for Streamlit and `http://127.0.0.1:8000/health` for backend when started.
- Older frontend smoke tests confirmed the dashboard loads and tabs render.

### Important Files For Future Work

Start here:
- `app/ui/streamlit_app.py` - dashboard tabs and controls
- `app/core/database.py` - schema, migrations, persistence, lifecycle, dedupe, scheduler state
- `app/services/autonomous_research_runner.py` - queue runner
- `app/services/research_scheduler.py` - scheduler/session control
- `app/services/lead_yield_report_service.py` - run productivity analytics and yield exports
- `app/services/memory_service.py` - memory/history snapshot and manual memory controls
- `app/agents/global_lead_hunter_agent.py` - main research orchestration
- `app/agents/export_agent.py` - export quality and export lifecycle
- `app/services/export_service.py` - Sales Action, simple sales, internal, generic CSV/JSON/MD/DOCX builders
- `app/services/lead_validation_service.py` - company/contact/phone/email/path validation
- `app/services/scoring_service.py` - high-ticket score logic
- `app/services/account_intelligence_service.py` - ICP, triggers, offer match, strategy
- `test_system.py` - broad functionality and regression test
- `tests/` - pytest suite

### Commands

Start both backend/frontend:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

Stop both:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop_all.ps1
```

Run functionality test:

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Run pytest:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Install dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Install Playwright Chromium:

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

### Current Limitations

- Public search reliability depends on available public providers and source pages.
- Without a configured search API, some arbitrary global locations may return weak/zero search results.
- Some real estate websites block normal public automated access; the system must not bypass them.
- Decision-maker/profile enrichment is intentionally conservative.
- Scheduler is controlled through the local app; it is not an OS-level background daemon.
- Long-running sessions should remain bounded by runtime/task/item limits.
- Simple exports intentionally hide internal debug data; use internal research export for diagnostics.


## Latest Phase 1 Memory/Lifecycle Work

Implemented targeted research memory and run lifecycle changes:
- Added safe schema/migration support for `research_runs`, `searched_queries`, `visited_domains`, and upgraded `exports`.
- Added lead lifecycle fields including first/last/current run IDs, last researched/exported timestamps, export status/count, duplicate/archive fields, lead version, normalized domain, and normalized company name.
- Added legacy migration behavior that assigns existing leads to `Legacy imported data` without deleting old data.
- Added helper functions for creating/completing/pausing/resuming research runs, assigning leads to runs, recording query/domain memory, skip checks, and recording lead exports.
- Wired Global Lead Hunter to create a run, assign saved leads, track visited domains, and complete run stats.
- Wired Search Agent to record searched query memory and skip repeated same-run queries.
- Wired approved exports to record export rows and lead export lifecycle fields.
- Updated README with research run memory notes.
- Updated `test_system.py` with lifecycle/memory tests.

Verification after this phase:
- `test_system.py` passed.
- `python -m pytest` passed with 25 tests.
- The sandboxed shell still cannot run the venv directly because the base Python lives outside the workspace, so tests were run with approved elevated execution.

## Phase 2 Search Queue Work

Implemented targeted search task queue planning:
- Added `search_tasks` table with run/location/niche/query/status/attempt/result/quality/cooldown fields.
- Added `SearchTaskCreate` / `SearchTaskRecord` models.
- Added `CountryResearchPlanner` with built-in plans for USA, UAE, India, and UK, plus generic fallback planning for unknown countries.
- Added query template rotation and country TLD hints.
- Added DB helpers for creating/listing/updating tasks, calculating task quality score, and selecting `get_next_search_task(run_id)`.
- Added duplicate prevention with a unique `(run_id, final_query)` index.
- Added UI support in Global Lead Hunter to create a research plan and show queued tasks without starting external browsing.
- Updated tests for country planning, rotation, duplicate prevention, next-task selection, cooldown skipping, completed-task skipping, and quality scoring.

Phase 2 verification:
- `test_system.py` passed.
- `python -m pytest` passed with 25 tests.

## Phase 3 Autonomous Batch Runner

Implemented controlled autonomous batch research:
- Added run progress columns to `research_runs`: current task, tasks completed/failed, queries used, pages visited, verified/strong leads found, duplicates skipped, rejected count, elapsed minutes, and remaining-to-goal estimate.
- Added runner safety/rate-limit fields to `research_runs`.
- Added `pause_run`, `resume_run`, and `stop_run` helpers.
- Added `update_research_run_progress` and `get_research_run`.
- Added `AutonomousResearchRunner` in `app/services/autonomous_research_runner.py`.
- Added `run_autonomous_research(run_id)` convenience function.
- Runner consumes queued `search_tasks`, uses existing search, official website verification, contact discovery, validation, quality filter, lead save/update, scoring, pitch, account intelligence, query memory, and domain memory.
- Runner stops on target strong leads, max queries, max pages, runtime, no pending tasks, pause/stop, search budget, hourly caps, or too many consecutive errors.
- Search failures, website timeouts, and candidate errors are logged and do not crash the whole run.
- Duplicate domains update/attach to existing leads instead of creating duplicate rows.
- Added mock-based autonomous runner tests so no live internet is needed.

Phase 3 verification:
- `test_system.py` passed.
- `python -m pytest` passed with 25 tests.

## Phase 4 Dynamic Depth And Timeout Handling

Implemented dynamic autonomous research depth:
- Added Level 1 quick candidate check in the autonomous runner.
- Added Level 2 official website confidence/relevance/location gating.
- Added Level 3 limited contact discovery for medium candidates.
- Added Level 5 website audit for strong candidates.
- Added Level 6 social enrichment and account strategy for Tier 1 candidates.
- Added adaptive page budgets: low 3 pages, medium 6, strong 12, Tier 1 20.
- Added runner timeout settings for search, page load, selector, total domain, and total task limits.
- Added task-level timeout handling that saves partial progress and continues.
- Added safe browser restart logging after crash or configured domain count; no personal browser profile/cookies/stealth/bypass behavior.
- Added website audit retry once on browser crash.
- Kept strict contact validation and verified PR/media email does not outrank better phone/contact paths.
- Added mock-based tests for weak/strong depth behavior, duplicate pre-skip, timeout continuation, page budgets, contact validation, and browser crash retry.

Phase 4 verification:
- `test_system.py` passed.
- `python -m pytest` passed with 25 tests.

## Main Files

- `app/ui/streamlit_app.py` - Streamlit dashboard.
- `app/main.py` - FastAPI backend.
- `app/core/database.py` - SQLite schema, migrations, persistence.
- `app/core/security_guard.py` - central compliance/safety layer.
- `app/core/permissions.py` - connector permission metadata.
- `app/core/location_presets.py` - country/city/area/niche/target dropdown presets.
- `app/agents/global_lead_hunter_agent.py` - main quality-first research workflow.
- `app/agents/query_planning_agent.py` - search query generation.
- `app/agents/search_agent.py` - public search candidate collection.
- `app/agents/official_website_verification_agent.py` - official website verification.
- `app/agents/contact_discovery_agent.py` - public business contact discovery.
- `app/agents/validation_agent.py` - multi-source validation.
- `app/agents/lead_quality_filter.py` - strict quality gate.
- `app/services/website_audit_service.py` - public website audit with Playwright Chromium support.
- `app/services/export_service.py` - CSV, JSON, Markdown, DOCX export.
- `test_system.py` - end-to-end functionality check.
- `README.md` - install/run/compliance instructions.

## What Was Implemented

### Local App Foundation

- Built a local Python project under `sales-agent-system`.
- Added FastAPI backend and Streamlit frontend.
- Added SQLite persistence.
- Added local dashboard at `http://127.0.0.1:8501`.
- Added backend health endpoint at `http://127.0.0.1:8000/health`.
- Added scripts:
  - `scripts/setup.ps1`
  - `scripts/start_backend.ps1`
  - `scripts/start_frontend.ps1`
  - `scripts/start_all.ps1`
  - `scripts/stop_all.ps1`
  - `scripts/run_tests.ps1`
- Fixed script startup issues caused by duplicate `Path`/`PATH` environment variables.
- Improved stop script to stop listeners on app ports using `netstat` fallback.

### Frontend UI Refinement

- Added a custom Streamlit theme block in `app/ui/streamlit_app.py`.
- Updated the visual design without changing backend logic.
- New UI styling includes:
  - Softer white/gray application background.
  - Darker, cleaner sidebar.
  - Teal primary action color.
  - Cleaner header section.
  - Improved tab styling.
  - More polished buttons.
  - Cleaner input/select styling.
  - Better bordered panels.
  - Cleaner dataframe/table surfaces.
- This was a code-only frontend change.
- The app was not restarted after this UI change, per user instruction.
- Tests were later run after this UI-only styling change and passed.
- A frontend smoke-test issue was fixed by restoring a semantic `st.title("Sales Research Agent System")` element while keeping the modern styling.
- Streamlit dataframe width deprecation warnings were cleaned up by replacing `use_container_width=True` with `width="stretch"`.

### Safety And Compliance

- Added central `SecurityGuard`.
- Requires human confirmation before external/public website actions.
- Blocks login/captcha/paywall/admin/account-like URLs.
- Checks robots.txt where applicable.
- Blocks disabled connectors.
- Avoids scraping personal LinkedIn profiles.
- Does not auto-send email, DMs, WhatsApp, forms, or outreach.
- Does not bypass captchas, login walls, paywalls, or anti-bot systems.
- Stores only public business-relevant information.
- Logs major decisions and blocked actions.

### Global Lead Hunter Workflow

Added a stronger quality-first workflow that:
- Accepts country, state/region, city, locality, niche, target type, optional keyword, high-ticket mode, research depth, max leads, max search queries, max pages per website, browser mode, and rate limit.
- Generates local-market-aware search queries.
- Uses configured search APIs when available.
- Falls back to DuckDuckGo public HTML search when no API key is set.
- Uses verified seed fallback candidates when public search returns no parseable results for supported markets.
- Verifies official websites before enrichment.
- Rejects weak/random candidates before review.
- Discovers public business contact paths.
- Validates sources.
- Audits websites in deep mode.
- Scores leads.
- Generates pitch angle and suggested first message.

### UI Improvements

- Replaced old "Smart Web Research" main path with "Global Lead Hunter".
- Added dropdown presets for:
  - Country
  - City
  - Target area/locality
  - Niche
  - Target type
- Added custom entry options for country/city/area/niche/target type.
- Added 100+ city/area combinations across major global markets.
- Added controls:
  - High-Ticket Mode
  - Research depth: fast/deep
  - Browser mode: headless/headed
  - Max leads
  - Max search queries
  - Max pages per website
  - Rate limit seconds
- Added explanation that Chromium is used without personal Chrome profile/cookies.
- Export tab now supports:
  - Approved qualified leads
  - Rejected leads debug export
  - Draft non-rejected leads

### Playwright Chromium

- `playwright` is in `requirements.txt`.
- Playwright was installed into the project virtual environment.
- Chromium was installed with Playwright.
- Website audit service can use Playwright Chromium.
- Default browser mode is headless.
- Optional headed/debug mode is available from the UI.
- Does not use personal Chrome profile, cookies, logged-in sessions, stealth plugins, or captcha bypass.
- Added clear error message if Chromium is missing:
  - `.\.venv\Scripts\python.exe -m playwright install chromium`
- Added Playwright Chromium check to `test_system.py`.

### Search And Fallback Behavior

- Public DuckDuckGo fallback was found to return zero parseable results in this local environment.
- Added verified official-site fallback coverage for important markets including:
  - Dubai
  - Abu Dhabi
  - Sharjah
  - Dallas
  - New York
  - Los Angeles
  - Miami
  - London
  - Toronto
  - Vancouver
  - Sydney
  - Singapore
  - Riyadh
  - Doha
- Added fallback official websites for known real estate companies, developers, brokerages, and agencies.
- Fixed issue where official sites were falsely rejected as blogs/aggregators because generic footer words like `news` or `blog` appeared anywhere on the page.
- Fixed duplicate candidate behavior so reruns merge/update existing leads rather than automatically rejecting them.

### Contact Discovery

The system checks public official/company pages for:
- Public business email.
- Public phone.
- WhatsApp link.
- Contact form URL.
- Company LinkedIn page URL.
- Facebook business page URL.
- Instagram business page URL.
- Sales office address when visible.

Rules implemented:
- Do not guess emails.
- Do not generate personal email patterns.
- Do not use private/bought/leaked contact databases.
- Do not scrape personal LinkedIn profiles.
- If no email is found, mark `email_status = not_found_publicly`.
- If no email is found but there is a legal contact path, use contact form/phone/WhatsApp/company page/official site.

### Decision-Maker Research

- Researches only official public company pages such as About, Team, Leadership, Management, and Contact pages.
- Stores public decision-maker name/title/source when available.
- Does not scrape personal LinkedIn profiles.
- Does not force private owner emails.
- If not found, marks decision-maker contact as not found from compliant public sources.

### Data Model

Added or supported fields including:
- `company_name`
- `official_website`
- `official_website_confidence_score`
- `country`
- `state_region`
- `business_category`
- `target_type`
- `email_status`
- `phone_status`
- `whatsapp_url`
- `contact_form_url`
- `company_linkedin_url`
- `facebook_url`
- `instagram_url`
- `source_urls`
- `decision_maker_confidence`
- `decision_maker_contact_status`
- `validation_sources`
- `validation_sources_count`
- `validation_status`
- `validation_notes`
- `confidence_score`
- `real_estate_relevance_score`
- `high_ticket_score`
- `lead_capture_gap`
- `website_audit_summary`
- `lost_opportunity_angle`
- `pitch_angle`
- `suggested_first_message`
- `contact_path`
- `has_valid_website`
- `has_contact_path`
- `location_match`
- `not_duplicate`
- `not_aggregator_only`
- `high_ticket_mode`
- `research_depth`
- `export_quality_status`
- `export_quality_notes`

SQLite migrations are handled by `init_db()` / `_ensure_lead_columns()`.

### Export Quality

- Earlier issue: export button created empty/0KB files when no approved leads existed.
- Fixed export flow to block empty exports.
- Default DOCX export was added.
- Approved export now runs a final quality check.
- Approved export includes only leads that:
  - Are approved.
  - Are verified or partially verified.
  - Have an official website.
  - Have at least one public contact path.
  - Have a clear website gap.
  - Have a pitch angle.
  - Are not duplicates.
  - Are not rejected.
- Rejected leads can be exported separately for debugging.

### Tests

Added/updated:
- `test_system.py`
- Existing pytest suite under `tests/`

Latest verified results:
- `python test_system.py` passed.
- `python -m pytest` passed with `25 passed`.

## Current Known Issues And Limitations

### Search Reliability Without API Keys

- DuckDuckGo public HTML fallback returned zero parseable results in this environment.
- The system now has verified fallback coverage for many major markets, but arbitrary custom countries/cities may still return 0 without Bing/Brave API.
- Bing or Brave API key is recommended for serious global search.

Expected improvement with API key:
- Without API key: discovery reliability around 40-60%, sometimes 0 for custom locations.
- With Bing/Brave key: discovery reliability around 75-90%, especially for arbitrary global searches.
- Verification and quality filtering still run locally either way.

### Verified Fallback Is Limited

- Fallback is not a full global business database.
- It covers selected high-value markets and known official companies.
- More fallback seed data can be added over time.

### Some Official Sites Block Automated Requests

- Some real estate websites return HTTP 403/429 or show bot/captcha/access restrictions.
- The system must not bypass those.
- It may still use verified seed metadata for known official websites, but audit/contact extraction may be incomplete if the site blocks normal public access.

### Decision-Maker Extraction Can Be Imperfect

- Public leadership pages are inconsistent.
- Names/titles can be noisy if the page layout is complex.
- It should be treated as a research signal, not final outreach identity.

### Public Contact Discovery Is Conservative

- It will not guess owner/founder emails.
- It will not scrape personal LinkedIn profiles.
- If no public email exists, it uses the best compliant contact path.

### Frontend/Backend State

- At the time this file was created, frontend and backend were stopped.
- To run again, use the commands below.

## Commands To Run

### Start Backend

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
powershell -ExecutionPolicy Bypass -File .\scripts\start_backend.ps1 -Port 8000
```

### Start Frontend

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
powershell -ExecutionPolicy Bypass -File .\scripts\start_frontend.ps1 -Port 8501 -BackendUrl http://127.0.0.1:8000
```

### Start Both

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

### Stop Both

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
powershell -ExecutionPolicy Bypass -File .\scripts\stop_all.ps1
```

### Open Local App

```text
http://127.0.0.1:8501
```

### Backend Health

```text
http://127.0.0.1:8000/health
```

### Install Dependencies

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Install Playwright Chromium

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
.\.venv\Scripts\python.exe -m playwright install chromium
```

### Run Functionality Test

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
.\.venv\Scripts\python.exe test_system.py
```

### Run Full Test Suite

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
.\.venv\Scripts\python.exe -m pytest
```

## Pending Work

- Add Bing or Brave Search API key support in `.env` if the user wants more reliable arbitrary global search.
- Add more verified fallback seed companies for more countries/cities.
- Add a UI page or button that explains rejected-lead reasons more clearly.
- Add optional export of search diagnostics and rejection reasons.
- Add more integration tests for real HTTP-blocked website behavior using mocked responses.
- Add persistent UI setting for default country/city/niche.

## 2026-05-13 Update - Lead Quality, Validation, Dedupe, Scoring, Export

### What Was Done

- Added `app/services/lead_validation_service.py` for strict company-name, email, phone, decision-maker, contact-path, and company-similarity validation.
- Added `phonenumbers` to `requirements.txt`.
- Installed `phonenumbers` into the local `.venv`.
- Improved official website verification so company names prefer schema.org organization names, metadata, titles, logo alt text, footer/legal names, and only then domain fallback.
- Added company-name confidence fields and manual-review handling for low-confidence names.
- Improved decision-maker extraction so names are only saved from official about/team/leadership-style pages, near titles like Founder, CEO, Managing Director, Director, Principal, Chairman, or Partner.
- Added decision-maker confidence handling; below 70 leaves decision-maker name/title blank.
- Improved email extraction with same-domain preference, generic business email support, source URL, and confidence scoring.
- Improved phone extraction with `phonenumbers` validation plus fallback filtering for dates, prices, property sizes, years, counters, and random numeric strings.
- Removed weak fallback where a plain website root was treated as a contact path.
- Improved dedupe by normalized official domain, email, phone, and similar company names; duplicates merge into one existing record.
- Prevented duplicate candidates from resurrecting already rejected duplicate leads.
- Added scoring caps: failed/not-started audit cap 70, no contact path cap 60, website confidence below 60 cap 50.
- Hot lead now requires official website confidence 80+, relevance 70+, valid company name, location match, valid contact path, verified/partially verified validation, not duplicate, and audit completed or approved/manual-reviewed.
- Added final-score information to score breakdown.
- Tightened export quality checks so main export only includes approved, verified/partially verified, clean, non-duplicate leads with a valid contact path, lead gap, and pitch angle.
- Added separate export support for `approved_leads`, `needs_manual_review`, and `rejected_leads`.
- Added confidence/source columns and score breakdown to exports.
- Added UI export option for `Needs manual review`.
- Fixed a database bug where `insert_source_event` had unrelated undefined lead-update code inside it.
- Added `scripts/generate_clean_sample_export.py`.
- Generated sample exports:
  - `exports/approved_leads_sample.csv`
  - `exports/approved_leads_sample.docx`
  - `exports/needs_manual_review_sample.csv`
  - `exports/rejected_leads_sample.csv`

### Tests Run

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 7.29s
```

### Commands To Run

Install updated dependency:

```powershell
cd C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run quality test:

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Generate clean sample exports:

```powershell
.\.venv\Scripts\python.exe scripts\generate_clean_sample_export.py
```

Start app:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

Stop app:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop_all.ps1
```

### Current Known Issues / Limitations

- Search quality still depends on public search availability; a Bing/Brave API key would improve global discovery reliability but is optional.
- The app still does not and should not scrape private LinkedIn profiles or guess personal emails.
- Decision-maker extraction is intentionally conservative; it may miss valid leaders if they are not clearly shown on official public pages.
- Export quality is now stricter, so fewer leads may export until reviewed/approved with valid contact paths.
- The local sandbox could not directly run `.venv\Scripts\python.exe` because the venv points to the user Python install; tests passed when run with elevated local execution.

## 2026-05-13 Update - Final Export Cleanup

### What Was Done

- Added `clean_company_name` handling to remove SEO/title suffixes after separators such as `|`, `-`, en dash, em dash, `:` and `/`.
- Added domain/brand matching so examples clean correctly:
  - `Meraas | A Dubai Based Master Developer` -> `Meraas`
  - `Luxury Real Estate Company in Dubai | Property Developers in Dubai | OMNIYAT` -> `OMNIYAT`
  - `Select Group - Dubai's Leading Premium Real Estate Developer` -> `Select Group`
- Added `contact_path_type`:
  - `email`
  - `phone`
  - `whatsapp`
  - `contact_form`
  - `inquiry_form`
  - `crm_form`
  - `social_page`
  - `weak_generic_url`
  - `none`
- Added `contact_path_quality`:
  - `strong`
  - `medium`
  - `weak`
- Weak contact paths no longer pass strict export quality checks.
- Weak contact paths cap score and prevent hot-lead classification.
- Search pages, homepage-only paths, newsletter subscription forms, and generic URLs are classified as weak.
- Added targeted contact rediscovery for high-confidence companies where:
  - official website confidence >= 80
  - real estate relevance >= 80
  - no contact path found on the first pass
- The retry checks:
  - `/contact`
  - `/contact-us`
  - `/enquire`
  - `/enquiry`
  - `/inquiry`
  - `/register-interest`
  - `/sales`
  - footer/contact links from the homepage
- Added export columns:
  - `Clean Company Name`
  - `Contact Path Type`
  - `Contact Path Quality`

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 5.68s
```

## Important Safety Reminder

The system should remain a permission-based, human-in-the-loop research assistant.

It should not:
- Auto-send outreach.
- Scrape private personal data.
- Scrape personal LinkedIn profiles.
- Bypass login walls, captchas, paywalls, or anti-bot systems.
- Guess private owner emails.
- Use bought/leaked/breached contact lists.

If a future request asks for those, do not implement it. Use public business contact paths only.

## 2026-05-13 Update - CEO Account Intelligence

### What Was Done

- Added CEO-level account intelligence models and service logic.
- Added ICP Fit Score with A+/A/B/C/Reject grading.
- Added trigger detection for project activity, high-ticket positioning, weak lead capture, missing booking, basic forms, WhatsApp without qualification, and multiple inquiry points without visible automation.
- Added evidence records for important lead fields with source URL, snippet, confidence score, and collection timestamp.
- Added account brief generation, offer matching, sales strategy output, discovery questions, objection handling, and lead tiering.
- Added final confidence fields:
  - `data_confidence_score`
  - `contact_confidence_score`
  - `sales_opportunity_confidence_score`
- Added do-not-contact flags and blocked flagged leads from the main approved export.
- Added database tables:
  - `lead_evidence`
  - `lead_triggers`
- Added lead columns for ICP score, tier, confidence, account brief, offer match, strategy, and flags.
- Added CEO DOCX report export:
  - `ceo_research_report_[date].docx`
- Added tier exports:
  - `tier_1_leads.csv`
  - `tier_2_leads.csv`
- Added Streamlit Intelligence tab with:
  - Research Run Summary
  - Tier 1 Leads
  - Needs Manual Review
  - Rejected Leads
  - Evidence Viewer
  - Trigger Evidence
  - Score Breakdown
  - Account Brief
  - Sales Strategy
  - Export CEO Report
- Added sample CEO report generator:
  - `scripts/generate_sample_ceo_report.py`
- Updated README with Intelligence tab, CEO report export, and updated test coverage.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 10.25s
```

### Sample Report Generated

```text
exports\ceo_research_report_sample.docx
```

### Local App Status

- Backend verified: `http://127.0.0.1:8000/health`
- Frontend verified: `http://127.0.0.1:8501/`
- In-app browser check passed: dashboard loaded and the Intelligence tab rendered.

### Current Known Limitations

- Search quality still depends on public search availability and source pages allowing normal public access.
- The system does not use private browser sessions, login-only pages, captcha bypass, LinkedIn personal profile scraping, or guessed owner emails.
- Trigger detection is evidence-based but heuristic; weak/ambiguous evidence is intentionally downgraded or sent to review.
- CEO-level strategy is generated from observed public website/contact/audit signals, not private sales data.

## 2026-05-13 Update - Contact Path Consistency

### What Was Done

- Added strict best-contact selection fields:
  - `best_contact_path`
  - `best_contact_path_type`
  - `best_contact_path_quality`
  - `best_contact_source_url`
- Added contact source/form fields:
  - `whatsapp_source_url`
  - `inquiry_form_url`
  - `crm_form_url`
- Updated contact discovery so the path value and type must match.
- Updated contact priority:
  1. email
  2. WhatsApp
  3. phone
  4. contact form
  5. inquiry/register-interest form
  6. CRM form
  7. company social page
  8. weak generic URL
  9. none
- Fixed cases where `/search`, homepage, newsletter, or generic URLs could be mislabeled as phone/email/WhatsApp.
- Added DB backfill on initialization so existing rows get normalized into consistent contact-path fields.
- Updated scoring, export quality, account intelligence, validation, pitch, and CEO report logic to use the best-contact fields.
- Updated export columns to include:
  - `Best Contact Path`
  - `Best Contact Path Type`
  - `Best Contact Path Quality`
  - `Best Contact Source`
  - `WhatsApp Source`
  - `Inquiry Form`
  - `CRM Form`

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 8.40s
```

### Local App Status

- Backend restarted and verified: `http://127.0.0.1:8000/health`
- Frontend restarted and verified: `http://127.0.0.1:8501/`

## 2026-05-13 Update - Company Name, Tier, and Email Intent Cleanup

### What Was Done

- Improved `clean_company_name` so SEO/title suffixes after separators are removed more reliably.
- Added support for real en dash and em dash separators in company title cleanup.
- Added `raw_company_title` so the original page title is preserved for traceability.
- Updated exports so the main `Business Name` column uses `clean_company_name`.
- Added `email_contact_intent` classification:
  - `sales_contact`
  - `general_contact`
  - `media_pr_contact`
  - `weak_contact`
- Updated email ranking so `sales@`, `enquiries@`, `inquiry@`, `leasing@`, and `partnerships@` outrank general and PR/media emails.
- Updated best-contact selection so media/PR emails are valid public contacts but do not outrank phone, WhatsApp, contact forms, or inquiry forms.
- Updated scoring so media/PR email gets fewer points than sales/general business contact.
- Fixed tier/status consistency:
  - rejected leads now get `Reject: do not contact`, not Tier 1/2/3
  - weak validation with no contact path is rejected
  - real companies with missing contact paths can be saved for later/manual review instead of becoming hot leads
  - final export accepts only `needs_review`/`approved` leads that pass the quality gate

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 8.36s
```

### Local App Status

- Backend restarted and verified: `http://127.0.0.1:8000/health`
- Frontend restarted and verified: `http://127.0.0.1:8501/`

## 2026-05-13 Update - Social Profile and Decision-Maker Link Enrichment

### What Was Done

- Stopped the local backend/frontend servers before making changes.
- Added `SocialEnrichmentAgent` and `SocialEnrichmentService`.
- Added safe public social enrichment for:
  - company LinkedIn
  - company Instagram
  - company Facebook
  - company X/Twitter
  - company YouTube
  - public decision-maker LinkedIn candidate URL
  - public professional decision-maker Instagram candidate URL
  - public leadership/team page URL
- Added compliance-safe behavior:
  - no login
  - no cookies
  - no personal browser profile
  - no LinkedIn/Instagram profile scraping
  - no auto-DM, follow, comment, or connection request
  - social/profile URLs are collected from official company pages or public search result URLs/snippets only
- Added confidence fields and status fields:
  - `company_linkedin_confidence`
  - `company_instagram_confidence`
  - `company_facebook_confidence`
  - `company_x_confidence`
  - `company_youtube_confidence`
  - `decision_maker_linkedin_confidence`
  - `decision_maker_instagram_confidence`
  - `decision_maker_profile_status`
  - `social_enrichment_status`
  - `social_enrichment_notes`
- Added run lifecycle fields:
  - `updated_since_last_export`
  - `export_status`
- Added a Streamlit `Social Enrichment` tab with filters, link review, re-run enrichment, approve/reject decision profile buttons.
- Added export columns for verified social links and social enrichment notes.
- Sanitized exports so uncertain decision-maker personal profile URLs do not leak through notes unless confidence is high or the profile is manually approved.
- Updated sample exports with verified company social links and a verified decision-maker profile.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 11.45s
```

### Sample Exports Regenerated

```text
exports\approved_leads_sample.csv
exports\approved_leads_sample.docx
exports\needs_manual_review_sample.csv
exports\rejected_leads_sample.csv
```

### Local App Status

- Backend is off.
- Frontend is off.

## 2026-05-14 Update - Phase 4A Runtime Stability

### What Was Done

- Added durable `research_run_checkpoints` and `research_run_items` database tables.
- Added runtime/checkpoint fields to `research_runs`.
- Added research status fields to `leads`:
  - `research_effort_level_reached`
  - `research_completion_status`
  - `partial_research_reason`
  - `public_contact_review_status`
  - `lead_journey_review_status`
  - `safe_outreach_summary`
  - `manual_review_reason`
- Updated the autonomous runner to checkpoint after task/item progress, duplicate skips, partial saves, new records, and updated records.
- Added per-item terminal states so completed/skipped candidates are not repeated in the same run.
- Improved resume behavior so interrupted running tasks become retry-safe and in-progress items are saved as partial.
- Added task/item timeout handling through the runner limits.
- Added safe user-facing wording so raw technical failure text does not leak into exports or outreach text.
- Kept compliance behavior unchanged: no private accounts, no login sessions, no captcha/access bypass, and no outreach automation.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: run lifecycle, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 19.44s
```

### Local App Status

- Backend was not started.
- Frontend was not started.

## 2026-05-14 Update - Phase 5 Clean Fresh Exports

### What Was Done

- Added run-scoped export selection through `get_leads_for_export(...)`.
- Added export scopes:
  - `current_run_only`
  - `never_exported_only`
  - `updated_since_last_export`
  - `selected_leads_only`
  - `all_approved_reexport` with explicit confirmation required
- Added no-redundant export behavior for unchanged previously exported leads.
- Added simple sales exports with plain-English columns only.
- Added internal research CSV exports with debug/confidence fields.
- Added DOCX header metadata for simple sales reports.
- Added safe first-message fallback for incomplete/technical lead journey text.
- Export history now marks exported leads with `export_status`, `last_exported_at`, `last_export_id`, increments `export_count`, and clears `updated_since_last_export`.
- Updated tests for fresh-only scopes, unchanged exported lead skipping, updated-after-export inclusion, explicit re-export confirmation, simple export cleanup, invalid phone/decision-maker blocking, export count increments, and explicit lead-ID DOCX export.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: run lifecycle, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 21.68s
```

### Sample Exports Generated

```text
exports\simple_sales_export_run_2_2026-05-14.csv
exports\simple_sales_export_run_2_2026-05-14.docx
exports\internal_research_export_run_2_2026-05-14.csv
```

### Local App Status

- Backend was not started.
- Frontend was not started.

## 2026-05-14 Update - Phase 4B Dynamic Effort Control

### What Was Done

- Added Phase 4B processing fields:
  - `effort_level_reached`
  - `processing_completion_status`
  - `partial_processing_reason`
  - `safe_summary`
  - `last_processing_stage`
  - `processing_time_seconds`
- Mapped the existing staged runner depth into processing effort levels:
  - Level 1: basic candidate check
  - Level 2: core verification
  - Level 3: required business field/contact review
  - Level 4: enhanced review
  - Level 5: account summary and sales strategy
- Updated scoring so Level 1/2 records and partial/skipped records cannot become hot leads.
- Updated account tiering so Tier 1 requires enhanced/account processing readiness when effort fields are present.
- Updated export quality gates so low-effort or partial/skipped processing records are not included in the main approved export.
- Added safe summary/export wording for partial records without exposing internal technical errors.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: run lifecycle, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 21.07s
```

### Local App Status

- Backend was not started.
- Frontend was not started.

## 2026-05-14 Update - Phase 6 Dashboard Controls and Final Integration

### What Was Done

- Added/finished the `Run Control` dashboard tab for controlled research runs.
- Added run setup controls for:
  - country
  - optional state/region
  - optional city
  - optional locality/area
  - niche
  - target type
  - target verified leads
  - high-ticket mode
  - research depth
  - max search queries
  - max total candidates/pages/items
  - max runtime minutes
  - task/item delays
- Added pre-run confirmation copy explaining max runtime and checkpoint/duplicate behavior.
- Added run monitor metrics for run ID, status, elapsed time, task progress, target progress, candidates reviewed, new/updated records, duplicates, rejected count, current task, and recent errors.
- Added pause, resume, stop, and logs controls.
- Added search task table with task status, query, attempts, counts, quality score, last error, and priority.
- Added task actions:
  - retry task
  - skip task
  - increase priority
  - lower priority
- Added lead review groups:
  - all leads
  - new in this run
  - seen before
  - updated since export
  - already exported
  - needs manual review
  - ready for manual outreach
  - rejected
  - archived
  - do not export
- Added lead review actions for archive and mark do-not-export.
- Added evidence/source notes viewer in the review tab.
- Updated the export tab to use fresh export scopes directly:
  - `current_run_only`
  - `never_exported_only`
  - `updated_since_last_export`
  - `selected_leads_only`
  - `all_approved_reexport`
- Added explicit warning/confirmation for full re-export.
- Added export buttons for:
  - simple sales CSV
  - simple sales DOCX
  - internal research CSV
  - CEO report DOCX
- Updated CEO report export so the dashboard can keep it scoped to the selected research run.
- Added `list_research_runs(...)` and priority support in `update_search_task(...)` for dashboard operation.
- Added Phase 6 tests for dashboard run creation, plan creation, progress reading, pause/resume/stop status updates, review action persistence, export scope behavior, and UI compile checks.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 24.92s
```

### Local App Status

- Backend was not started.
- Frontend was not started.
- To run locally, use `powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1`, then open `http://127.0.0.1:8501`.

## 2026-05-14 Update - Phase 7 Scheduler, Queue Operations, and Long-Run Control

### What Was Done

- Added persistent scheduler configuration and state through a new `scheduler_state` table.
- Added scheduler settings:
  - `scheduler_enabled`
  - `target_record_count`
  - `max_runtime_minutes_per_session`
  - `max_tasks_per_session`
  - `max_records_processed_per_session`
  - `max_consecutive_failures`
  - `auto_pause_when_target_reached`
  - `auto_resume_next_session`
  - `skip_unchanged_records`
  - `skip_previously_exported_records`
- Added scheduler state tracking:
  - status
  - current verified count
  - completed sessions
  - last run ID
  - last started/completed timestamps
  - processed records
  - duplicate skips
  - unchanged/exported skips
  - failure count
- Added `ResearchScheduler` service to coordinate existing research runs, existing queue tasks, checkpoints, dedupe, and export memory.
- Scheduler sessions now create or resume a run, apply per-session limits, run the existing autonomous runner, save progress, and update scheduler counts.
- Added pause/resume/stop controls that update both scheduler state and the selected run where applicable.
- Added target-reached behavior with auto-pause support.
- Added scheduler dashboard tab with:
  - enable scheduler
  - start session
  - pause session
  - resume session
  - stop session
  - session progress
  - queue progress
  - duplicate skip count
  - previously exported skip count
  - current verified count
  - target remaining
- Kept the app dark-theme only and shortened tab labels so the main navigation fits cleanly.
- Added scheduler tests using a mock runner so no live internet is needed.
- Verified the local frontend in the in-app browser at `http://127.0.0.1:8501`.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 23.08s
```

### Frontend Smoke Test

- Backend health passed: `http://127.0.0.1:8000/health`
- Frontend loaded: `http://127.0.0.1:8501`
- Browser check confirmed tabs and Scheduler controls render:
  - Sources
  - Runs
  - Scheduler
  - Leads
  - Intel
  - Social
  - Review
  - Exports
  - Logs
  - Cfg

### Local App Status

- Backend is running on `http://127.0.0.1:8000`.
- Frontend is running on `http://127.0.0.1:8501`.

## 2026-05-14 Update - Canonical Lead Merge Status Fix

### What Was Done

- Fixed the duplicate merge status conflict where a stronger duplicate candidate could merge into a canonical lead but keep an old system-rejected status.
- Added canonical merge decision fields:
  - `rejection_type`
  - `rejection_reason`
  - `manual_review_status`
  - `canonical_lead_id`
  - `merged_from_lead_ids`
  - `merge_notes`
  - `quality_recalculated_at`
  - `needs_manual_review`
- Added merge recalculation logic:
  - system-rejected canonical leads can upgrade to `needs_review` when new duplicate data fixes the issue
  - manual rejections remain rejected and are flagged for manual review
  - `do_not_export` decisions remain protected
  - old rejection reasons clear when quality gates pass
  - duplicate merge notes are rewritten into one clear non-conflicting message
- Protected lifecycle fields during canonical merges so incoming duplicate defaults cannot clear `do_not_export`, export history, or manual rejection metadata.
- Updated export filtering so main exports include canonical leads only and exclude duplicate children, merged/rejected rows, archived rows, `do_not_export`, manual rejects, and system rejects.
- Added regression tests for:
  - system-rejected lead upgraded after duplicate adds strong contact path
  - manual rejected lead not auto-upgraded
  - `do_not_export` lead not auto-upgraded
  - canonical lead receives stronger contact path
  - old rejection reason clears after upgrade
  - no conflicting "passed filter but rejected" note
  - main export includes upgraded canonical lead
  - main export excludes duplicate child row
- Added `scripts/generate_canonical_merge_sample_export.py`.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 18.76s
```

### Sample Export Generated

```text
exports\canonical_merge_sample_export.csv
```

Verification:

- Emaar-style system-rejected lead upgraded to `needs_review`.
- Manual rejected sample stayed `rejected`.
- Duplicate candidate did not create a separate export row.
- Export contains no "passed strict lead quality filter; rejected" conflict.

## 2026-05-14 Update - Run Yield Report, Sales Action Export, and Memory Page

### What Was Done

Run Yield Report:
- Added `app/services/lead_yield_report_service.py`.
- Added `generate_lead_yield_report(run_id)` support with optional explicit connection use.
- Added productivity metrics:
  - total tasks created/completed/failed
  - items reviewed
  - candidates found
  - new records created
  - existing records updated
  - duplicates skipped
  - rejected records
  - needs-review records
  - approved records
  - export-ready records
  - records exported
  - average export-ready records per task
  - average verified records per task
  - top/worst city/state
  - top/worst target type
  - top/worst query/task label
  - timeout/failure count
  - skip count by reason
  - export skip count by reason
- Added quality interpretation:
  - Target reached.
  - Discovery produced candidates but quality gates rejected most records.
  - Discovery source may be weak for this market.
  - This market has already been heavily researched.
  - Run reliability needs review before scaling.
- Added recommended next action.
- Added exports:
  - `run_yield_report_run_[run_id]_[date].csv`
  - `run_yield_report_run_[run_id]_[date].md`
- Added Run Yield Report UI section inside the Runs tab.
- Added yield report output to `scripts/live_acceptance_test.py`.
- Fixed export-ready count so unchanged previously-exported leads are not counted as fresh/export-ready unless included in the current run export.

Sales Action Export:
- Added the cleaner human-use sales export:
  - `sales_action_export_run_[run_id]_[date].csv`
  - `sales_action_export_run_[run_id]_[date].docx`
- Added `ExportAgent.export_sales_action(...)`.
- Added `ExportService.export_sales_action(...)`.
- Added exact sales action columns:
  - Company Name
  - Website
  - Country
  - City
  - Business Type
  - Readiness Status
  - Best Contact Method
  - Contact Value
  - Email
  - Phone
  - WhatsApp
  - Contact Page
  - Company LinkedIn
  - Instagram
  - Why This Lead Is Good
  - Main Opportunity
  - Suggested First Message
  - Follow-Up Message
  - Discovery Questions
  - Status
  - Last Researched
- Added UI buttons:
  - Export Sales Action CSV
  - Export Sales Action DOCX
- Sales Action export rules:
  - uses `clean_company_name`
  - excludes raw page titles
  - excludes score JSON/debug/internal notes/raw errors
  - excludes uncertain decision-maker data
  - excludes invalid phone values
  - excludes rejected/archived/duplicate/do-not-export records
  - excludes unchanged previously-exported records by default
  - maps Contact Value from the actual best contact method

Memory Page:
- Added `app/services/memory_service.py`.
- Added new Streamlit `Memory` tab.
- Tables shown:
  - Researched Domains
  - Search/Task History
  - Export History
  - Duplicate Merge History
  - Skipped Records
- Filters added:
  - run_id
  - country
  - city
  - status
  - exported/not exported
  - duplicate/merged
  - cooldown
- Actions added:
  - view canonical lead
  - clear cooldown manually
  - archive record
  - unarchive record
  - mark do_not_export
  - remove do_not_export with confirmation
- This is visibility/control only. It does not start research, add data sources, or send outreach.

### Tests Added

Run Yield Report tests:
- counts calculate correctly
- high duplicate run shows duplicate warning
- low candidate run shows discovery warning
- failed task run shows reliability warning
- target reached run shows target reached
- CSV/Markdown report export works

Sales Action Export tests:
- allowed columns only
- uses clean company name
- Contact Value matches best contact method
- rejected records excluded
- duplicate child records excluded
- already exported unchanged records excluded by default
- uncertain decision-maker data excluded
- invalid phone excluded
- raw/debug text excluded
- DOCX export works

Memory tests:
- memory page code compiles
- domain memory displays records
- export history displays records
- duplicate merge history displays records
- skipped records display
- filters work
- clearing cooldown updates database
- archive/unarchive updates lead state
- do_not_export add/remove updates lead state

### Tests Run

```powershell
$env:PYTHONPATH='.\.venv\Lib\site-packages'
& 'C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
$env:PYTHONPATH='.\.venv\Lib\site-packages'
& 'C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m pytest --basetemp .pytest_tmp_run -p no:cacheprovider
```

Result:

```text
25 passed in 20.79s
```

### Latest Capability Answers

Can it produce fresh usable leads live?
- Yes, through controlled public-source research and the live acceptance test flow.
- Honest limitation: live yield depends on discovery source health. Without Bing/Brave/API search keys, arbitrary market discovery may be weaker.

Can it avoid duplicates?
- Yes. It uses normalized domain memory, query memory, run item state, canonical duplicate merge, export memory, and duplicate child exclusion.

Can it export clean data?
- Yes. The Sales Action export is the cleanest manual-use output. Internal research export remains detailed/debug-oriented.

Can it tell why a run worked or failed?
- Yes. Run Yield Report explains productivity, weak discovery, duplicate-heavy runs, quality-gate rejection, failures/timeouts, best/worst task groups, and recommended next action.

### Local App Status

- The latest updates did not start or restart the frontend/backend.
- To run locally, use `powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1`, then open `http://127.0.0.1:8501`.

## 2026-05-15 Update - Brave Search API Metering and $10 Monthly Budget Guard

### What Was Done

Brave Search API integration:
- Added metered Brave Search provider service:
  - `app/services/brave_search_service.py`
- Rewired `app/connectors/smart_web_search_connector.py` so Brave is used as an approved public search provider only when configured.
- Brave results are normalized candidate URLs with:
  - title
  - url
  - snippet
  - source provider
  - query
  - rank
  - searched_at
- Brave results do not become leads directly. They still pass through:
  - searched query memory
  - official website verification
  - contact discovery
  - lead quality filter
  - dedupe/canonical merge
  - review/export gates

Security controls:
- The real Brave API key was not saved into source files.
- `.env.example` contains placeholders only.
- API keys are read from environment variables.
- Logs/scripts may use masked key values for local diagnostics, but the frontend does not display API key status or masked key values.
- Logs record request metadata but never Authorization headers or API keys.
- A source scan found no real Brave API key in project files.

Usage accounting:
- Added `api_usage` table to SQLite through `app/core/database.py`.
- Added helpers:
  - `record_api_usage`
  - `get_api_usage_count`
  - `get_api_usage_summary`
  - `list_api_usage`
- Every Brave web search call counts as one request.
- Limit-blocked calls are recorded with `requests_used = 0`.
- Timeout/rate-limit/non-200 attempts are recorded safely.

Brave config added:
- `BRAVE_SEARCH_API_KEY`
- `BRAVE_SEARCH_ENABLED`
- `BRAVE_SEARCH_ENDPOINT`
- `BRAVE_SEARCH_MONTHLY_BUDGET_USD=25`
- `BRAVE_SEARCH_COST_PER_REQUEST=0.005`
- `BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT=5000`
- `BRAVE_SEARCH_MONTHLY_SOFT_LIMIT=4000`
- `BRAVE_SEARCH_MONTHLY_HARD_STOP=5000`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_RUN=50`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_DAY=100`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_TASK=1`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD=2`
- `BRAVE_SEARCH_RESULTS_PER_QUERY=10`
- `BRAVE_SEARCH_DELAY_SECONDS=1.2`
- `BRAVE_SEARCH_TIMEOUT_SECONDS=20`
- `BRAVE_SEARCH_COUNTRY`
- `BRAVE_SEARCH_LANGUAGE=en`
- `BRAVE_SEARCH_SAFESEARCH=moderate`

Budget behavior:
- Treats Brave Search as `$5 per 1,000 requests`, or `$0.005/request`.
- `$25/month` equals roughly 5,000 theoretical requests.
- Monthly soft limit at 4,000 requests:
  - UI warns that the soft limit has been reached or would be reached.
  - Confirmed runs are still allowed unless the projected hard stop would be exceeded.
- Monthly hard stop at 5,000 requests:
  - Brave calls are blocked before spending another request.
  - Message shown/logged:
    - `Monthly Brave Search hard stop reached. Increase limit or wait until next billing cycle.`
  - Brave-backed runner tasks pause safely instead of retrying indefinitely.
- Per-run limit is 50 requests.
- Per-day limit is 100 requests.
- Per-task limit is 1 request.
- Per-lead limit is 2 requests.
- Pre-run estimate calculates:
  - max requests allowed this run
  - estimated max run cost
  - requests used today
  - requests used this month
  - remaining daily allowance
  - remaining monthly requests
  - remaining monthly budget
  - projected monthly requests
  - projected monthly cost
  - soft-limit warning
  - hard-stop block

UI updates:
- Added Brave API Usage panel to dashboard areas where runs/search are configured.
- Panel shows:
  - Brave enabled
  - usage and budget counters only; no API key status or masked key display in the frontend
  - requests used today
  - cost today
  - requests used this month
  - cost this month
  - monthly budget
  - remaining budget
  - monthly soft limit
  - monthly hard stop
  - remaining daily allowance
  - per-run/per-task limits
  - last API status/error
- Start-run flow blocks if projected monthly usage would hit/exceed the hard stop.
- Start-run flow continues to require user confirmation before running.

Documentation and utility:
- Updated `.env.example`.
- Updated `README.md`.
- Added optional one-request smoke script:
  - `scripts/brave_smoke_test.py`
- Smoke script runs only if `.env` has:
  - `BRAVE_SEARCH_ENABLED=true`
  - `BRAVE_SEARCH_API_KEY=...`

### Tests Added

Mocked Brave tests now cover:
- API key read from env.
- Missing API key disables Brave cleanly.
- Key masking.
- One Brave search records one usage row.
- Cost estimate uses `$0.005/request`.
- Per-run limit enforcement.
- Per-day limit enforcement.
- Per-task limit enforcement.
- Query memory skips repeated queries.
- 429 response records rate-limit status and does not crash.
- Timeout retries once then fails safely.
- Search results normalize correctly.
- Brave results do not directly become leads.
- `$25` budget equals roughly 5,000 theoretical requests.
- Soft-limit warning triggers at 4,000 monthly requests.
- Hard-stop blocks calls at 5,000 monthly requests.
- Projected monthly hard-stop blocks run start.
- Usage resets by calendar month.
- UI compiles with Brave usage panel.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 21.68s
```

### Live Brave Smoke Test Status

Command:

```powershell
.\.venv\Scripts\python.exe scripts\brave_smoke_test.py
```

Result:

```text
Brave smoke test skipped: BRAVE_SEARCH_ENABLED=true and BRAVE_SEARCH_API_KEY are required in .env.
```

Reason:
- The real API key was intentionally not written into `.env` or any project file from the assistant side to avoid exposing it in code/tool history.

### Current Limitations

- Live Brave discovery will remain disabled until the user puts the API key into local `.env` and sets `BRAVE_SEARCH_ENABLED=true`.
- Normal tests use mocked Brave responses and do not prove live Brave result quality.
- `git` was not available in the current Windows shell, so no git diff/status summary could be produced from the terminal.

### Local App Status

- No frontend or backend server was started/restarted for the Brave budget update.
- To run locally, use:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

## 2026-05-15 Update - Plain-English Sales Table and Sales/Action Exports

### Purpose

The user-facing lead table and sales/action exports were still too technical for daily sales use. They showed internal labels such as validation status, contact path quality, confidence fields, processing status, and export quality fields.

This update keeps all internal database fields and internal/debug exports intact, but adds a clean plain-English output layer for the dashboard and sales/action exports.

### Files Changed

- `app/services/export_service.py`
- `app/ui/view_models.py`
- `app/ui/streamlit_app.py`
- `test_system.py`
- `tests/test_frontend_view_models.py`

### Plain Sales Columns

The sales/action export now includes only:

- Company
- Website
- Location
- Business Type
- Contact Method
- Contact Details
- Contact Page
- Company LinkedIn
- Instagram
- Why This Is A Good Lead
- What To Check Before Contacting
- Best Next Action
- Suggested First Message
- Lead Usefulness
- Review Needed?
- Last Checked

The sales/action export no longer exposes technical/debug fields such as:

- `validation_status`
- `contact_path_quality`
- `email_confidence`
- `phone_confidence`
- `export_quality_status`
- `processing_completion_status`
- score JSON
- raw audit/debug wording

### Plain-English Logic

Added shared plain-English sales row generation:

- `build_plain_sales_rows(records, include_do_not_contact=True)`

Added translation helpers:

- `plain_validation_status()`
- `plain_contact_quality()`
- `plain_email_intent()`
- `plain_phone_status()`

Examples:

- `verified` -> `Company and website look verified.`
- `partially_verified` -> `Looks like a real company, but review once before outreach.`
- strong contact path -> `Contact method looks usable.`
- medium contact path -> `Contact method may be usable, but review once.`
- Media/PR email -> `Media/PR inbox. Use only if no better contact exists.`

### Contact Output

Contact methods are now practical labels:

- Email
- WhatsApp
- Phone
- Website contact form
- Website inquiry form
- Website lead form
- Company social page
- Needs review

Contact details now contain the actual value to use: email address, phone, WhatsApp URL, form URL, or company social page.

Media/PR emails are treated as lower priority. If phone, WhatsApp, or a contact/inquiry form exists, the sales/action export prefers that route and adds a review note.

### Lead Usefulness

Added `Lead Usefulness`:

- Ready to contact
- Review before contact
- Save for later
- Do not contact

Sales/action exports exclude `Do not contact` rows. The UI can still show them in the plain table so the user knows why they are not ready.

### Frontend Changes

The default dashboard lead tables now use plain-English fields through `records_to_dataframe()`.

The older technical view is still available through:

- `Advanced details`

This keeps the main UI useful for a non-technical operator while preserving debugging detail for development.

### Safe Message Cleanup

Suggested first messages continue to use the safe fallback if technical wording is detected.

Blocked from sales/action output:

- captcha
- scraping
- bypass
- access controls
- internal audit failed
- blocked by security
- stack trace

### Tests

Required tests run:

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
25 passed
```

Browser sanity check:

- Opened `http://127.0.0.1:8501`
- Confirmed no Streamlit traceback.
- Confirmed the `Leads` page loads and advanced details are hidden behind `Advanced details`.

### Runtime Note

Streamlit was restarted because the running process still had a stale import cache after the new shared sales row builder was added.

Current local services:

- Backend: `http://127.0.0.1:8000`
- Frontend: `http://127.0.0.1:8501`

## 2026-05-15 Update - Remove Brave Key Status From Frontend

### Purpose

The Brave usage dashboard showed whether the API key was configured and displayed a masked key value. That is not needed in the frontend. The app should show usage, limits, cost, and run-budget information without exposing key status or masked key fragments to the UI.

### Files Changed

- `app/ui/streamlit_app.py`
- `tests/test_streamlit_app_smoke.py`
- `README.md`
- `WORKLOG.md`

### UI Changes

Removed from the frontend:

- `API key configured`
- masked Brave key display
- `Search API key` metric in Discovery Source Health

Kept in the frontend:

- Brave enabled status
- requests used today
- daily limit
- cost today
- monthly usage
- monthly budget
- remaining budget
- per-run limit
- per-task limit
- last API status/error
- pre-run cost estimate and budget warning

The backend still checks the `.env` configuration and enforces Brave limits. The API key remains in `.env` only and is not shown in the dashboard.

### Test Coverage

Added a Streamlit smoke regression that checks `app/ui/streamlit_app.py` does not contain:

- `API key configured`
- `Search API key`
- `masked_api_key`

### Verification

Required tests run:

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
test_system.py passed
26 passed
```

Server restart:

- Restarted backend on `http://127.0.0.1:8000`
- Restarted frontend on `http://127.0.0.1:8501`

Runtime checks:

- Backend `/health` returned `200`.
- Frontend returned `200`.
- Browser check confirmed no Streamlit traceback.
- Browser check confirmed the Sources tab shows `Brave API Usage` without `API key configured`, `Search API key`, or masked key text.

## 2026-05-15 Update - Frontend Stale Process Restart

### Issue

The in-browser frontend crashed again after the database/import fixes. The active Streamlit error log showed:

```text
ImportError: cannot import name 'get_reusable_existing_lead_for_domain' from 'app.core.database'
```

This was not a missing-code issue in the current files. The current `app/core/database.py` includes `get_reusable_existing_lead_for_domain`, and the Streamlit smoke test imports the app successfully. The crash came from the already-running Streamlit process holding a stale imported `app.core.database` module from before the latest code changes.

### Fix

Restarted only the local app processes:

- Stopped the stale frontend process listening on `127.0.0.1:8501`.
- Stopped the stale backend process listening on `127.0.0.1:8000`.
- Restarted backend with `scripts/start_backend.ps1`.
- Restarted frontend with `scripts/start_frontend.ps1`.

Current running services:

- Backend: `http://127.0.0.1:8000`
- Frontend: `http://127.0.0.1:8501`

### Verification

Streamlit smoke test:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_streamlit_app_smoke.py -q
```

Result:

```text
1 passed
```

Backend HTTP check:

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health
```

Result:

```text
200 {"status":"ok","mode":"local"}
```

Frontend HTTP check:

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8501
```

Result:

```text
200
```

Fresh frontend error log after restart:

```text
Uvicorn server started on 127.0.0.1:8501
```

No new import traceback appeared after restart.

### Notes

- No code changes were needed for this crash because the fixed functions already exist in the current code.
- If the browser still shows the old traceback, refresh the page so the in-app browser reconnects to the restarted Streamlit process.

## 2026-05-15 Update - Cooldown And Canonical Merge Fix For Repeated Strong Leads

### Issue

Strong repeated domains could be blocked too aggressively by domain cooldowns, and strong duplicate candidates could merge into an existing canonical lead while the final canonical status stayed `rejected`.

Observed bad pattern:
- Candidate domain is a real company and passes the strict lead quality filter.
- Candidate has `validation_status = verified`.
- Candidate has a strong public contact path such as WhatsApp/email/contact form.
- Candidate is detected as a duplicate and merged into the canonical lead.
- Old system rejection/status is preserved, so the row says both “passed strict lead quality filter” and `rejected`.

This was wrong unless the canonical lead was manually rejected, archived, or marked `do_not_export`.

### Fix

Updated `app/core/database.py`:
- Added typed domain cooldown memory fields to `visited_domains`:
  - `cooldown_type`
  - `cooldown_reason`
  - `last_quality_status`
  - `last_canonical_lead_id`
- Added safe migration helper `_ensure_visited_domain_columns()`.
- Added cooldown types:
  - `complete_lead_cooldown`
  - `weak_rejected_source_cooldown`
  - `incomplete_data_retry_cooldown`
  - `manual_block_cooldown`
- Updated `mark_domain_visited()` to save cooldown type/reason, canonical lead id, and quality status.
- Updated `should_skip_domain()` so:
  - manual blocks, archived leads, `do_not_export`, exported unchanged leads, and complete unchanged leads still skip immediately.
  - incomplete/system-rejected domains can be lightly rechecked instead of blindly skipped.
  - same-run domains with no lead still skip as already researched.
- Hardened canonical merge decision logic:
  - system-rejected leads can upgrade to `needs_review` when new duplicate data fixes validation/contact/quality gates.
  - manually rejected leads preserve rejection and require manual review.
  - `do_not_export` and archived leads do not auto-upgrade.
  - old system rejection reasons are cleared when the canonical lead now passes quality gates.
  - reject-tier values are cleared when a canonical lead is upgraded.
  - archived state is protected during duplicate merges.

Updated `app/agents/global_lead_hunter_agent.py`:
- Prevented the final Global Lead Hunter status pass from overwriting a canonical merge upgrade back to `rejected`.
- Added final note cleanup so rejected rows cannot keep contradictory text like “Passed strict lead quality filter; rejected.”
- Domain memory now records `complete_lead_cooldown` for accepted complete leads and `manual_block_cooldown` for user-blocked leads.

Updated `app/services/memory_service.py`:
- Memory dashboard data now exposes the new cooldown fields.

Updated `test_system.py`:
- Added coverage for:
  - system-rejected lead upgrading after duplicate adds strong contact path.
  - weak validation upgrading when new duplicate is verified and contact path is strong.
  - Sobha-style WhatsApp duplicate upgrading to `needs_review`.
  - manually rejected lead not auto-upgrading.
  - `do_not_export` lead not auto-upgrading.
  - archived lead not auto-upgrading.
  - `complete_lead_cooldown` skipping unchanged complete leads.
  - `incomplete_data_retry_cooldown` allowing lightweight recheck.
  - `manual_block_cooldown` skipping fully.
  - duplicate child rows staying out of main export.
  - contradictory “passed strict filter but rejected” notes not appearing.

### Behavior After Fix

If a duplicate candidate improves a system-rejected canonical lead and now passes:
- `validation_status` verified/partially verified
- official website confidence >= 60
- real estate relevance >= 70
- strong/medium best contact path
- valid clean company name
- not archived
- not `do_not_export`
- not manually rejected

Then the canonical lead becomes:
- `status = needs_review`
- `export_quality_status = candidate`
- old system rejection reason cleared
- `updated_since_last_export = true` if it was previously exported unchanged

If the canonical lead was manually blocked, the system preserves the block and adds a clear note.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
25 passed in 19.74s
```

### Local App Status

- No frontend/backend server was started or restarted by this change.
- No new integrations, private data collection, restricted-source access, or outreach automation were added.

## 2026-05-15 Update - Provider Smoke Test And Action Record Output Fix

### Issue

Known domains on cooldown could still look like useless skip rows in the main output vocabulary. The urgent requirement was to treat cooldown as a processing-budget control only, not as a reason to hide saved business records.

The user-facing output needed to show saved active records as reusable records, and the action export needed plain CRM-style columns for manual use.

### Fix

Updated `app/core/database.py`:
- Changed reusable cooldown payload status to:
  - `result_status = existing_record_reused`
- Changed user-facing reuse note to:
  - `Existing saved record reused. Reprocessing skipped to save budget.`
- Added record-style payload aliases:
  - `company_name`
  - `best_available_method`
  - `best_available_value`
  - `review_status`
  - `last_reviewed`
- `get_full_lead_records()` now carries `result_status` and `reuse_reason` for cooled-down reusable canonical records.

Updated `app/agents/global_lead_hunter_agent.py`:
- Main diagnostics now show reusable cooldown records as:
  - `decision = Existing record reused`
  - `result_status = existing_record_reused`
- Cooldown-only records without a usable canonical record are now marked:
  - `result_status = skipped_internal_only`
  - `reason = recently_processed_no_saved_record`
- These skip-only rows are meant for diagnostics only.

Updated `app/services/autonomous_research_runner.py`:
- Reusable cooled-down domains now checkpoint as `existing_record_reused`.
- No extra processing/search budget is spent for those domains.

Updated `app/services/export_service.py` and `app/agents/export_agent.py`:
- Sales/action CSV output now uses the requested action-record columns:
  - Company Name
  - Website
  - Country
  - City
  - Business Type
  - Best Available Method
  - Best Available Value
  - Email
  - Phone
  - WhatsApp
  - Contact Page
  - Company LinkedIn
  - Instagram
  - Why This Record Is Useful
  - Suggested Next Step
  - Suggested First Message
  - Review Status
  - Last Reviewed
- Default action export filename is now:
  - `action_records_run_[run_id]_[date].csv`
- Action export still excludes rejected, archived, duplicate child, do_not_export, invalid phone, invalid decision-maker, skipped-only, and debug-only rows.

Updated `app/ui/streamlit_app.py`:
- Diagnostics now count `existing_record_reused`.
- Memory page wording now says `Existing record reused`.

Added `scripts/provider_smoke_test.py`:
- Runs a controlled provider smoke test for Dubai real estate developer / premium brokerage searches.
- Uses max 5 Brave provider requests for the smoke test.
- Masks the provider key.
- Creates a fresh run through the existing Global Lead Hunter path.
- Uses fixed Dubai queries.
- Disables decision-maker/social enrichment inside the smoke test to avoid adding profile enrichment behavior.
- Reuses existing saved records instead of showing cooldown-only rows.
- Generates:
  - `action_records_run_[run_id]_[date].csv` when usable records pass export gates.
  - `provider_smoke_diagnostics_run_[run_id]_[date].csv`
- Prints a truthful `PASS`, `STRONG PASS`, or `FAIL` report.

Updated `test_system.py`:
- Updated action export assertions for the new action-record columns.
- Updated cooldown reuse assertions for `existing_record_reused`.
- Added provider smoke report status checks:
  - 0 usable records = `FAIL`
  - 1 usable record = `PASS`
  - 5+ usable records = `STRONG PASS`

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
25 passed in 23.12s
```

### Provider Smoke Test Run

```powershell
.\.venv\Scripts\python.exe scripts\provider_smoke_test.py
```

Result:

```text
PROVIDER SMOKE TEST REPORT
run_id: 0
provider: Brave Search API
provider_requests_used: 0
estimated_cost: 0.0
provider_errors: ['provider error: Brave Search API key is missing']
raw_results_returned: 0
saved_records_reused: 0
new_records_created: 0
duplicate_records_merged: 0
rejected_records: 0
usable_records_produced: 0
action_export_path:
internal_diagnostics_path:
FAIL
fail_reason: provider error
```

Important:
- No Brave requests were spent.
- The script did not print an API key.
- The local environment did not have `BRAVE_SEARCH_API_KEY` configured for this run.

### Current Limitation

The provider smoke script is ready, but it cannot produce live provider-backed records until `BRAVE_SEARCH_API_KEY` and `BRAVE_SEARCH_ENABLED=true` are present in `.env` or the shell environment.

### Local App Status

- No frontend/backend server was started or restarted by this change.
- No new external provider beyond the existing Brave provider was added.
- No private data collection, restricted-source access, social/profile enrichment, or outreach automation was added.

## 2026-05-15 Update - Brave `.env` Loading And Provider Smoke Test Fix

### Issue

The provider smoke test reported:

```text
Brave Search API key is missing
```

even after the user added `BRAVE_SEARCH_API_KEY` and `BRAVE_SEARCH_ENABLED=true` to the local `.env`.

### Fix

Updated `app/core/config.py`:
- Added `ENV_PATH = PROJECT_ROOT / ".env"`.
- Added `load_project_env(override=False)`.
- Config now explicitly loads `.env` from the project root.

Updated `scripts/provider_smoke_test.py`:
- Loads `.env` before importing app/config modules.
- Uses `python-dotenv` with `override=True` for the smoke script so local `.env` values win over stale shell values.
- Prints only safe provider diagnostics:
  - `brave_enabled: yes/no`
  - `brave_key_configured: yes/no`
  - masked key only
- Does not print or log the real API key.

Updated `.env.example`:
- Added a short Brave Search API comment.
- Keeps `BRAVE_SEARCH_API_KEY=` empty.

Updated `app/connectors/smart_web_search_connector.py`:
- For UAE/Dubai Brave searches, the app no longer sends the `country=AE` parameter because the live provider returned HTTP 422 for that parameter.
- The query still includes Dubai/UAE wording, so discovery remains market-targeted.

Updated `app/services/brave_search_service.py`:
- Non-200 Brave responses now record the HTTP status plus a short response detail.
- The API key and authorization headers are still never logged.

Updated `scripts/provider_smoke_test.py`:
- `raw_results_returned` now reflects returned/candidate volume more accurately in the report.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
25 passed in 28.93s
```

### Provider Smoke Test Run

```powershell
.\.venv\Scripts\python.exe scripts\provider_smoke_test.py
```

Result:

```text
PROVIDER SMOKE TEST REPORT
run_id: 18
provider: Brave Search API
brave_enabled: yes
brave_key_configured: yes
masked_provider_key: brave_********iu8P
provider_requests_used: 5
estimated_cost: 0.025
provider_errors: []
raw_results_returned: 25
saved_records_reused: 0
new_records_created: 5
duplicate_records_merged: 1
rejected_records: 1
usable_records_produced: 5
action_export_path: C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system\exports\action_records_run_18_2026-05-15.csv
internal_diagnostics_path: C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system\exports\provider_smoke_diagnostics_run_18_2026-05-15.csv
STRONG PASS
```

### Local App Status

- No frontend/backend server was started or restarted by this change.
- The live provider smoke test spent 5 Brave requests, estimated at `$0.025`.
- No outreach automation, private data collection, restricted-source access, or profile enrichment was added.

## 2026-05-15 Update - Cooldown Reuse Output For Existing Leads

### Issue

Cooldown skips saved processing/API budget, but the user-facing result could show only a bare skip reason such as:

```text
Domain is on cooldown until ...
```

That hid useful saved lead data even when a canonical lead already existed in the database with a company name, website, and public contact path.

### Fix

Updated `app/core/database.py`:
- Added `REUSED_EXISTING_LEAD_REASON`.
- Added `get_reusable_existing_lead_for_domain(conn, domain_or_url)`.
- The helper returns a reusable canonical lead payload when:
  - the domain normalizes correctly
  - a canonical lead exists
  - the lead is not archived
  - the lead is not marked `do_not_export`
  - the lead is not manually blocked
  - the lead has company name, website, and a usable public business contact path
- Returned payload includes:
  - `result_status = reused_existing_lead`
  - `canonical_lead_id`
  - clean company name
  - website
  - country/city/business type
  - best contact path/type/quality
  - email/phone/WhatsApp/contact page
  - company LinkedIn/Instagram
  - lead status/export status
  - last researched date
  - cooldown type/reason
  - reuse reason
- `get_full_lead_records()` now includes `domain_memory`, `result_status`, and `reuse_reason` when a cooled-down canonical lead is reusable, so internal exports can show cooldown/reuse context.

Updated `app/agents/global_lead_hunter_agent.py`:
- When `should_skip_domain()` returns true, the agent now checks for a reusable canonical lead.
- If reusable data exists, diagnostics show:
  - `decision = Existing lead reused`
  - `result_status = reused_existing_lead`
  - saved lead/contact fields
  - reuse reason
- If no usable canonical lead exists, diagnostics stay internal skip-only:
  - `result_status = skipped`
  - reason includes `no usable canonical lead found`

Updated `app/services/autonomous_research_runner.py`:
- Domain skip path now records `reused_existing_lead` item state when a saved canonical lead can be reused.
- The runner still avoids reprocessing and spending extra search/API budget.
- If no reusable lead exists, it remains a skip-only internal item.

Updated `app/services/export_service.py`:
- Internal research export now includes:
  - `Canonical Lead ID`
  - `Result Status`
  - `Reuse Reason`
  - `Domain Cooldown Type`
  - `Domain Cooldown Reason`
- Simple/sales exports remain clean and sales-facing; they do not include skip-only cooldown rows.

Updated `app/ui/streamlit_app.py`:
- Research diagnostics now highlight cooldown domains shown as “Existing lead reused”.
- Memory page cooldown controls now include:
  - `View Existing Lead`
  - `Force Recheck Domain`
- Force recheck requires confirmation because it can use additional processing/API budget.

Updated `test_system.py`:
- Added/updated coverage for:
  - cooldown domain with canonical lead returns `reused_existing_lead`
  - reused lead includes best contact path
  - cooldown domain without canonical lead returns skip-only/internal behavior
  - sales/simple export does not include skip-only cooldown rows
  - already exported unchanged reused lead is not exported by default
  - selected re-export can export the reused canonical lead when explicitly allowed
  - internal export includes cooldown reason and canonical lead id
  - UI contains “Existing lead reused” and “Force Recheck Domain”

### Behavior After Fix

Cooldown now means:

```text
Do not reprocess this domain right now.
```

It no longer means:

```text
Hide or forget the saved lead.
```

When a complete canonical lead is on cooldown, users can see its saved company/contact data without spending more search or website-processing budget.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
25 passed in 26.27s
```

### Local App Status

- No frontend/backend server was started or restarted by this change.
- No new integrations, private data collection, restricted-source access, or outreach automation were added.

- Then open:

```text
http://127.0.0.1:8501
```

## 2026-05-15 Update - Brave Monthly Cap Increased to $25

### What Was Done

Updated Brave Search API budget protection from the previous `$10/month` cap to the new `$25/month` cap.

Config defaults updated in `app/core/config.py` and `.env.example`:
- `BRAVE_SEARCH_MONTHLY_BUDGET_USD=25`
- `BRAVE_SEARCH_COST_PER_REQUEST=0.005`
- `BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT=5000`
- `BRAVE_SEARCH_MONTHLY_SOFT_LIMIT=4000`
- `BRAVE_SEARCH_MONTHLY_HARD_STOP=5000`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_RUN=50`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_DAY=100`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_TASK=1`
- `BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD=2`
- `BRAVE_SEARCH_RESULTS_PER_QUERY=10`
- `BRAVE_SEARCH_DELAY_SECONDS=1.2`

Budget behavior after update:
- Brave Search is still treated as `$5 per 1,000 requests`, or `$0.005/request`.
- `$25/month` equals roughly 5,000 theoretical requests.
- Monthly soft warning now triggers at 4,000 requests.
- Monthly hard stop now blocks Brave API calls at 5,000 requests.
- Per-run/day/task/lead limits remain conservative so one run cannot burn the whole monthly cap.

Additional safety improvement:
- `app/services/brave_search_service.py` now checks both:
  - configured monthly request limits
  - configured dollar budget converted to request capacity
- This means if someone later misconfigures request limits above the dollar budget, Brave calls still stop when the monthly dollar budget would be reached.
- `monthly_budget_request_limit` is included in Brave status output so UI/tests can verify budget-derived capacity.

Documentation updated:
- `README.md` now documents the `$25/month` budget, 5,000 monthly request cap, 4,000 soft limit, and 5,000 hard stop.

Tests updated:
- `test_system.py` now expects:
  - `$25` monthly budget
  - `5000` theoretical requests
  - `4000` soft-limit trigger
  - `5000` hard-stop block
  - projected monthly hard-stop behavior near 5,000 requests

Source scans:
- Confirmed old `$10`, `2,000`, `1,600`, and `1,900` Brave budget values are no longer present in app/docs/tests/worklog.
- Confirmed the real Brave API key was not written into app/docs/tests/scripts/worklog files.

### Tests Run

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 24.51s
```

### Local App Status

- No frontend or backend server was started or restarted for this change.
- This was a config, service, documentation, test, and worklog update only.

## 2026-05-15 Update - Brave Import Crash Fix

### Issue

The Streamlit app crashed with:

```text
ImportError: cannot import name 'BRAVE_SEARCH_COST_PER_REQUEST' from 'app.core.config'
```

Observed path:
- `app/ui/streamlit_app.py` imports `BraveSearchService`.
- `app/services/brave_search_service.py` directly imported individual Brave config constants from `app.core.config`.
- During Streamlit hot reload, an older cached `app.core.config` module can be reused without the newest constant names, causing an import-time crash even though the file on disk contains the constant.

### Fix

Updated `app/services/brave_search_service.py`:
- Replaced direct named imports from `app.core.config` with module import:
  - `from app.core import config as app_config`
- Added `_config_value(name, default)` fallback lookup.
- Added default Brave config constants inside the service module.
- `BraveSearchSettings` now uses safe defaults and environment values instead of requiring every constant to exist as an importable name at module import time.

Why this matters:
- The dashboard should no longer crash if Streamlit reloads `brave_search_service.py` while holding a cached/stale `app.core.config` module.
- The service still reads the same `.env` values and current config when available.
- No API behavior, budget numbers, data collection behavior, or outreach behavior changed.

### Tests Run

Compile check:

```powershell
.\.venv\Scripts\python.exe -m py_compile app\services\brave_search_service.py app\ui\streamlit_app.py test_system.py
```

Result:

```text
passed
```

Project test script:

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Streamlit smoke test:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_streamlit_app_smoke.py
```

Result:

```text
1 passed
```

Full pytest:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 19.84s
```

### Local App Status

- No server was started or restarted by this fix.
- If the existing Streamlit window still shows the old traceback, refresh the page. If Streamlit keeps the stale process state, restart the local app with:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

## 2026-05-15 Update - Brave Database Import Crash Fix

### Issue

The Streamlit app still crashed after the previous import fix, now with:

```text
ImportError: cannot import name 'get_api_usage_count' from 'app.core.database'
```

Observed path:
- `app/ui/streamlit_app.py` imports `BraveSearchService`.
- `app/services/brave_search_service.py` still directly imported newly added database helper names:
  - `get_api_usage_count`
  - `get_api_usage_summary`
  - `record_api_usage`
  - `should_skip_query`
- Streamlit can keep a cached older `app.core.database` module during hot reload. That older module may not expose newly added helper names, causing an import-time crash.

### Fix

Updated `app/services/brave_search_service.py` again:
- Removed direct named imports from `app.core.database`.
- Replaced them with module import:
  - `from app.core import database as app_database`
- Added wrapper helpers inside Brave service:
  - `_record_api_usage`
  - `_get_api_usage_count`
  - `_get_api_usage_summary`
  - `_should_skip_query`
- Added local fallback SQL for `api_usage` if Streamlit has a stale database module without the newer helper functions.
- Added `_ensure_api_usage_table(conn)` fallback table/index creation.

Why this matters:
- Brave service can now import even if Streamlit holds a stale database module.
- Usage accounting still works through official database helpers when available.
- If those helpers are unavailable in a stale process, the fallback keeps the UI alive and preserves API usage accounting.
- No search budget behavior changed.
- No data acquisition or outreach behavior changed.

### Tests Run

```powershell
.\.venv\Scripts\python.exe -m py_compile app\services\brave_search_service.py app\ui\streamlit_app.py test_system.py
```

Result:

```text
passed
```

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
25 passed in 19.99s
```

### Local App Status

- No frontend/backend restart was performed by this fix.
- If the current browser tab still shows the old traceback, the running Streamlit process may still be stale. Refresh first; if still stale, restart with:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

## 2026-05-15 Update - Brave Lead Output Final Quality Cleanup

### Purpose

Brave Search was producing real candidates, but the final user-facing output still needed clearer business classification, target-fit labeling, branch-office handling, and plain-English contact review notes.

This update keeps the app compliant and human-in-the-loop. It does not add new data sources, outreach automation, private data collection, profile enrichment, or restricted-source access.

### Backend Changes

- Added `business_entity_type` to lead records.
  - Values: `Individual luxury agent`, `Agent team`, `Brokerage office`, `Premium brokerage`, `Real estate developer`, `Project marketing company`, `Property consultant`, `Unknown / needs review`.
- Added `target_match_status`.
  - Values: `Exact fit`, `Good adjacent fit`, `Needs review`, `Not a fit`.
- Added `contact_review_note` for branch/corporate/general contact warnings.
- Added `STRICT_TARGET_MATCH=false` config in `.env.example` and app config.
- Added classifier helpers in `lead_validation_service.py`:
  - `classify_business_entity_type(...)`
  - `classify_target_match_status(...)`
  - `is_brokerage_office_url(...)`
  - `build_contact_review_note(...)`
- Updated SQLite migrations and lead persistence so the new fields are saved and updated.
- Updated Global Lead Hunter and Autonomous Runner to save entity type, target match, and contact review notes for new/merged leads.
- Updated lead quality filtering:
  - Strict target mode rejects non-Exact-fit leads before review/export.
  - Non-strict mode allows Exact fit and Good adjacent fit, while Needs review stays out of sales/action export.
- Updated final export quality gate so sales exports do not include Not-a-fit or Needs-review target matches.

### Branch / Office Page Handling

Official brokerage branch pages are no longer hard-rejected solely because they are not root domains.

Recognized brokerage/office path signals include:

- `office`
- `brokerage`
- `estate-agents`
- `real-estate-agents`
- `san-francisco-brokerage`
- `branch`
- `locations`

Example behavior:

- `sothebysrealty.com/.../san-francisco-brokerage` is classified as `Brokerage office`.
- If relevance, identity, and contact signals are present, it can be `verified` or `partially_verified` and routed to review instead of being rejected only for deep path structure.

### Sales / Action Export Changes

Updated sales/action export columns to be plain-English and operator-focused:

- Company
- Website
- Location
- Business Type
- Business Entity Type
- Target Match
- Contact Method
- Contact Details
- Contact Page
- Company LinkedIn
- Instagram
- Why This Is A Good Lead
- What To Check Before Contacting
- Best Next Action
- Suggested First Message
- Lead Usefulness
- Last Checked

The final sales/action export still excludes:

- rejected records
- archived records
- do_not_export records
- duplicate child rows
- skipped/cooldown-only rows
- invalid phone/person data
- technical/debug fields
- raw score JSON
- internal error text
- Needs-review target matches

Internal research exports still keep technical/debug fields separately.

### Suggested Message Behavior

Suggested messages now adapt to the business entity type:

- Individual luxury agent:
  - Focuses on buyer/seller inquiries and booked conversations.
- Agent team / Brokerage office / Premium brokerage:
  - Focuses on routing inquiries to the right person and booking qualified appointments.
- Developer / Project marketing company:
  - Focuses on public project inquiry journey, speed-to-lead, and routing serious buyers into booked appointments.

The message stays safe:

- no scraping language
- no API language
- no cooldown language
- no confidence-score language
- no fake claims
- no auto-outreach

### UI Impact

- Main lead table uses the plain sales row builder, so it now shows:
  - Business Entity Type
  - Target Match
  - plain next action
  - contact review notes
- Added a `Strict Target Match` toggle in Global Lead Hunter.
  - Default comes from `STRICT_TARGET_MATCH`.
  - When enabled, only Exact-fit leads can reach sales/action export.

### Tests Added / Updated

Added regression coverage for:

- Joel Goodrich-style page -> `Individual luxury agent`
- Compass Luxury -> `Premium brokerage`
- Sotheby's office URL -> `Brokerage office`
- brokerage office path is not auto-rejected only due to non-root URL
- developer target + individual agent -> `Needs review`
- developer target + premium brokerage -> `Good adjacent fit`
- strict target mode excludes non-Exact-fit from sales/action export
- corporate/general phone creates contact review note
- sales/action export includes Business Entity Type and Target Match
- final sales/action export excludes technical field names

### Test Results

The local `.venv\Scripts\python.exe` launcher currently points to a missing base Python path, so it cannot start directly in this environment. Tests were run with the Codex bundled Python runtime while loading installed project packages from `.venv\Lib\site-packages`.

Compile check:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m py_compile app\services\lead_validation_service.py app\services\export_service.py app\agents\official_website_verification_agent.py app\agents\global_lead_hunter_agent.py app\services\autonomous_research_runner.py app\agents\lead_quality_filter.py app\core\database.py app\models\lead.py app\models\global_research.py app\ui\streamlit_app.py test_system.py
```

Result:

```text
passed
```

Main test script:

```powershell
$env:PYTHONPATH='.venv\Lib\site-packages'
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
$env:PYTHONPATH='.venv\Lib\site-packages'
$env:TMP='<project>\.tmp_pytest'
$env:TEMP='<project>\.tmp_pytest'
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -o cache_dir=.tmp_pytest\.pytest_cache
```

Result:

```text
26 passed in 34.55s
```

Note: pytest temp/cache had to be redirected into the project because Windows denied access to `C:\Users\Pratik\AppData\Local\Temp\pytest-of-Pratik`.

## 2026-05-15 - Run Visibility, Save Confirmation, and Export Option Clarity

### Purpose

The UI now makes it clear where records from a research run are saved, how to find them later, and which export option exports only the selected/current run. This phase did not add new data sources, private data collection, outreach automation, or new integrations.

### Backend / Service Changes

Added `app/services/run_visibility_service.py`.

This service centralizes UI-safe run/export visibility helpers:

- `resolve_run_selection()`
  - Converts UI choices (`Latest Run`, `Specific Run ID`, `All Runs`) into the actual run filter used by tables and exports.
- `filter_records_by_run()`
  - Filters records by `first_seen_run_id`, `last_seen_run_id`, or `current_run_id`.
- `freshness_label()`
  - Converts internal lifecycle fields into one clear row label:
    - `New in this run`
    - `Existing record reused`
    - `Updated in this run`
    - `Duplicate merged`
    - `Already exported before`
    - `Needs review`
    - `Not exportable`
- `build_current_run_summary()`
  - Produces the Current Run Summary panel data:
    - run ID/name/location/niche/target/status/timestamps
    - new records saved
    - existing records reused
    - duplicates skipped
    - rejected records
    - needs-review records
    - export-ready records
    - last checkpoint time
- `build_run_saved_confirmation()`
  - Produces the “Run Saved Successfully” confirmation after a run completes/stops.
- `candidate_records_for_export_scope()`
  - Provides candidate records for an export preview without generating a file.
- `build_export_preview_summary()`
  - Counts selected and skipped records before export:
    - total selected
    - new/reused/updated
    - already-exported skipped
    - rejected skipped
    - duplicate child rows skipped
    - archived/do_not_export skipped
- `build_run_export_filename()`
  - Creates readable run-scoped file names:
    - `sales_action_export_run_[run_id]_[country]_[city]_[date].csv`

### UI Changes

Added a Current Run Summary panel to the relevant dashboard areas:

- Runs
- Leads
- Review
- Exports
- Memory

The panel includes the note:

```text
Records from this run are saved in the local database and linked to this Run ID.
```

Added “Where did my records go?” helper text:

```text
Your records are saved locally in SQLite under this Run ID. You can find them in:
Leads tab: all saved records; Review tab: records needing action; Exports tab: export records from this run; Memory tab: history, duplicates, skipped records, and previous runs.
```

Added a run selector in:

- Leads
- Review
- Exports
- Memory

Run selector options:

- `Latest Run`
- `Specific Run ID`
- `All Runs`

Default behavior:

- `Latest Run` is selected by default.
- `Export this run only` requires a selected run and does not run against `All Runs`.

Lead tables now show a clear `Record Status` label so users do not have to infer freshness/export state from internal fields.

### Export UI Changes

Export scope names are now plain English in the UI:

- `Export this run only`
- `Export records never exported before`
- `Export records updated since last export`
- `Export only selected records`
- `Re-export all approved records`

Each scope shows a short explanation before export.

Exports now have a preview step before files are created:

- selected run ID
- export option
- total records selected
- new records
- existing reused records
- updated records
- already-exported skipped
- rejected skipped
- duplicate/blocked skipped

The UI no longer generates the file immediately when changing options. It waits for the explicit `Generate Export` button.

The Exports tab now clearly shows:

- whether old records are included
- whether already-exported unchanged records are included

Default:

- old records included: `No`
- already-exported unchanged records included: `No`

### Export Agent Changes

Sales/action, simple sales, and internal research export file names now include run, country, and city when a run is selected.

Example:

```text
sales_action_export_run_24_UnitedArabEmirates_Dubai_2026-05-15.csv
```

The export logic still respects the existing fresh-only/idempotent rules:

- rejected records excluded
- archived records excluded
- do_not_export records excluded
- duplicate child rows excluded
- old unchanged exported records excluded by default
- current-run exports scoped by selected run ID

### Test Updates

Added/updated coverage for:

- new run creates a usable run ID
- new records are linked to the selected/current run
- reused records show `Existing record reused`
- latest-run selector returns the most recent non-legacy run
- `Export this run only` excludes unrelated old-run records
- export preview counts selected/skipped records correctly
- export file names include run ID/country/city
- export scope labels are plain English
- run-saved confirmation is generated
- rejected/archived/do_not_export/duplicate child rows are excluded by default

Adjusted the Streamlit smoke-test timeout from 10 seconds to 30 seconds because the dashboard now initializes run, memory, export, scheduler, and source-health panels during the test harness run. The test still fails on real Streamlit exceptions.

### Test Results

Commands run:

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
26 passed in 30.11s
```

## 2026-05-15 - Windows `.venv` Repair Script and Setup Documentation

### Purpose

Added local environment repair tooling for Windows so the project can recreate a broken Python virtual environment cleanly. This phase did not change app logic, database schema, lead/search behavior, export behavior, or compliance rules.

### Why This Exists

Python virtual environments are tied to the base Python installation that created them. On Windows, `.venv\pyvenv.cfg` stores a `home` path pointing to the original Python install and `.venv\Scripts\python.exe` depends on it. If that base Python install is missing or moved, the reliable fix is to recreate `.venv`.

### Files Changed

- Added `scripts\recreate_venv.ps1`
- Updated `scripts\setup.ps1`
- Updated `.gitignore`
- Updated `README.md`

### `scripts\recreate_venv.ps1`

The repair script:

- confirms it is running from the project root
- prints that `.env` is preserved
- stops local backend/frontend using `scripts\stop_all.ps1` when available
- checks Python in this priority:
  - `py -3.12`
  - `py`
  - `python`
- prints the selected Python version
- deletes only `.venv`
- creates a fresh `.venv`
- upgrades pip
- installs `requirements.txt`
- installs Playwright Chromium with:

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

- verifies:

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip --version
```

- runs:

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest
```

If Python is missing, it prints:

```text
Python not found. Install Python 3.12 from python.org, tick Add python.exe to PATH, then rerun this script.
```

### `scripts\setup.ps1`

`setup.ps1` now checks whether `.venv\Scripts\python.exe` exists and can run. If the venv launcher is missing or broken, it tells the user to run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1
```

This avoids silently continuing with a broken environment.

### `.gitignore`

Confirmed/added local-only entries:

- `.env`
- `.venv/`
- `__pycache__/`
- `.pytest_cache/`

### README

Added a `Fix broken .venv on Windows` section explaining:

- install Python 3.12 if `py`/`python` is missing
- select `Add python.exe to PATH`
- run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1
```

- `.env` is not deleted
- `.env` may contain the Brave API key and must not be committed

### Verification

PowerShell syntax check:

```powershell
$script = Get-Content -Raw scripts\recreate_venv.ps1; [scriptblock]::Create($script)
```

Result:

```text
PowerShell syntax OK
```

Main test:

```powershell
.\.venv\Scripts\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Pytest:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```text
26 passed in 42.74s
```

## 2026-05-15 - Final Sales Action Cleanup: Company Names and Plain-English Next Actions

### Purpose

Improved final Sales Action table quality for non-technical business use. This phase did not change Brave usage, search routing, database schema, integrations, outreach behavior, or private data/compliance rules.

### Company Name Cleanup

Added stronger fallback handling for overly generic saved names.

Problem fixed:

- `leaddevelopment.ae` could appear as `Lead`.

Current behavior:

- one-word `Lead` is treated as generic
- domain brand fallback derives `Lead Development` from `leaddevelopment.ae`
- Sales Action output displays `Lead Development`, not `Lead`

Updated helpers in `app/services/lead_validation_service.py`:

- `is_generic_company_name()`
  - now treats one-word weak labels like `Lead`, `Home`, `Contact`, `About`, `Property`, `Properties`, `Development`, `Developer`, and industry-only names as generic.
- `domain_brand_fallback()`
  - converts domain brands into readable names.
  - Examples:
    - `leaddevelopment.ae` -> `Lead Development`
    - `sobharealty.com` -> `Sobha Realty`
    - `betterhomes.com` -> `Better Homes`
- `clean_company_name()`
  - if the saved/title name is generic, falls back to the domain-derived brand when available.
- `is_valid_company_for_export()`
  - validates the improved display name instead of rejecting a record only because the stored raw clean name was generic.

### Sales Action Table Cleanup

Updated `app/services/export_service.py`.

Sales Action rows now use a display company name built from:

1. `clean_company_name`
2. `company_name`
3. `business_name`
4. domain fallback if the chosen name is generic

For reused existing records, the final user-facing review note is now:

```text
Existing saved record reused. Check details once before outreach.
```

It no longer shows internal lifecycle/cooldown phrasing such as:

- `existing_record_reused`
- `cooldown`
- `Reprocessing skipped`

Default good-record check note is now:

```text
Nothing major. Ready for manual review.
```

This keeps the Sales Action table focused on what a business owner should do next.

### Sales Action Export Behavior

The Sales Action export still excludes:

- rejected records
- aggregator/listicle/blog rejected rows
- duplicate child rows
- archived rows
- do_not_export rows
- old unchanged exported rows by default
- internal/debug fields
- cooldown-only rows
- raw technical errors

### Tests Added / Updated

Added regression coverage for:

- `leaddevelopment.ae` does not clean/display as only `Lead`
- generic one-word names trigger domain fallback
- `leaddevelopment.ae` becomes `Lead Development`
- reused existing records get the plain-English review note
- aggregator/listicle rejected rows are excluded from Sales Action export
- Sales Action export has no cooldown/internal lifecycle text

### Test Results

Direct `.venv\Scripts\python.exe` execution failed during this run because `.venv\pyvenv.cfg` still points to the missing base install:

```text
C:\Users\Pratik\AppData\Local\Programs\Python\Python312\python.exe
```

That is the broken-venv condition handled by:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1
```

Tests were verified with the bundled Codex Python runtime plus project `.venv\Lib\site-packages`.

Main test:

```powershell
$env:PYTHONPATH='.venv\Lib\site-packages'
$env:TMP=(Resolve-Path '.pytest_tmp_run')
$env:TEMP=(Resolve-Path '.pytest_tmp_run')
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Pytest:

```powershell
$env:PYTHONPATH='.venv\Lib\site-packages'
$env:TMP=(Resolve-Path '.pytest_tmp_run')
$env:TEMP=(Resolve-Path '.pytest_tmp_run')
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -o cache_dir=.pytest_tmp_run\.pytest_cache
```

Result:

```text
26 passed in 34.16s
```

## 2026-05-15 - Dark Operator Dashboard Frontend Overhaul

### Purpose

The Streamlit frontend was reorganized into a simpler dark operator dashboard for a non-technical business owner. This was a frontend-only pass: the existing backend services, lead-search logic, Brave API routing, database lifecycle, dedupe, scoring, and export rules were left intact.

### New Default UI Flow

The app now opens into a cleaner sidebar navigation:

- Dashboard
- Find Leads
- Review Leads
- Export
- Runs
- Memory
- Settings

The older technical tab workflow is still present in the file for reference/backward compatibility, but the new operator dashboard renders first and stops before the old tab UI. Advanced/raw details are hidden behind expanders instead of appearing in the default workflow.

### Dashboard

The Dashboard page now shows operator-level cards:

- Latest Run
- Leads Found
- Ready To Review
- Ready To Export
- Brave Used Today
- Estimated Cost Today
- Duplicate Skips
- Last Export

Primary action buttons route the user toward:

- Start New Lead Run
- Review Leads
- Export Sales File
- View Memory

### System Check

Added `app/services/system_check_service.py`.

`run_system_check(conn)` checks:

- backend health
- database connection
- `.env` presence
- Brave Search availability and budget status
- Playwright package availability
- export folder writability
- latest run state
- memory/query/task/export tables
- key Python dependencies

The UI shows a simple result:

- Ready
- Needs attention
- Failed

Technical check details are hidden under `Show technical details`.

### Find Leads Page

The lead-run setup is now organized into:

1. Choose Market:
   - Country
   - City
   - Niche
   - Target Type

2. Set Limits:
   - Target Leads
   - Max Brave Requests
   - Max Runtime

3. Advanced settings:
   - high-ticket mode
   - research depth
   - max tasks
   - max candidates/items
   - task delay
   - item delay
   - strict target match

The page uses the existing `GlobalLeadHunterAgent` and `ResearchTarget`; no lead-search behavior was changed.

### Run Monitor

The Runs/Find Leads pages show clean progress metrics:

- Status
- Brave requests
- Estimated cost
- Runtime used
- New records
- Existing reused
- Duplicates skipped
- Ready for review

Raw search task tables and yield details are hidden under advanced run details.

### Review Leads

The default Review Leads table uses plain-English sales-facing columns from the existing view model:

- Company
- Website
- Location
- Business Type
- Contact Method
- Contact Details
- Why Good / Why This Is A Good Lead
- What To Check
- Best Next Action
- Lead Usefulness
- Last Checked

Default actions:

- Approve
- Reject
- Save for Later
- Mark Do Not Export
- Open Website
- Copy/review suggested message

Technical fields remain available only under `Advanced details`.

### Export Page

Export scopes are shown with plain labels:

- Export this run only
- Export records never exported before
- Export records updated since last export
- Export only selected records
- Re-export all approved records

The export page now shows a preview before file generation:

- selected run
- records to export
- records skipped
- whether old records are included
- whether previously exported records are included

Primary button:

- Export Sales Action File

Secondary buttons:

- Export Sales Action DOCX
- Export Internal Debug CSV

### Memory Page

Memory is now presented as a control/visibility page instead of a raw technical dump.

Cards show:

- Researched Domains
- Exported Records
- Duplicate Merges
- Cooldown Records
- Do Not Export

Tables are placed inside expanders:

- Researched Domains
- Search and Task History
- Export History
- Duplicate Merge History

Record actions remain available:

- View Existing Record
- Archive
- Unarchive
- Remove Do Not Export
- Clear Cooldown

### Settings Page

Settings shows:

- Brave on/off
- whether Brave key exists without exposing the actual key
- usage today
- cost today
- monthly budget
- monthly usage
- remaining budget
- per-run limit
- dark theme default
- connector settings

The real Brave key is not printed or shown.

### UI Components Added

Reusable Streamlit helpers added in `app/ui/streamlit_app.py`:

- `metric_card`
- `status_badge`
- `section_header`
- `info_card`
- `lead_usefulness_badge`
- `cost_estimate_card`
- `render_run_monitor_cards`

The CSS now enforces a dark SaaS-style palette with card surfaces, teal/cyan accent actions, green/yellow/red badges, dark inputs, and less visual clutter. User-facing HTML snippets escape dynamic text before rendering so internal values cannot break the dashboard layout.

### Tests Added / Updated

Updated:

- `tests/test_streamlit_app_smoke.py`
- `test_system.py`

Coverage added:

- Streamlit app imports through `streamlit.testing`
- new plain navigation labels exist
- Run System Check UI entry exists
- export labels are plain English
- app source does not expose forbidden API-key wording
- `run_system_check()` returns a status
- system check does not mutate lead records

### Test Results

Direct `.venv\Scripts\python.exe` still cannot launch because the local venv points at a missing base Python install. The verified workaround was the bundled Codex Python runtime with project site-packages.

Focused Streamlit smoke test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_streamlit_app_smoke.py -q
```

Result:

```text
3 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest initially failed because Windows denied access to `C:\Users\Pratik\AppData\Local\Temp\pytest-of-Pratik`. Rerunning with `TMP`, `TEMP`, and `--basetemp` pointed inside the project passed:

```powershell
$env:TMP="C:\Users\Pratik\Documents\Codex\2026-05-11\you-are-a-senior-full-stack\sales-agent-system\.tmp"
$env:TEMP=$env:TMP
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest
```

Result:

```text
27 passed
```

## 2026-05-15 - Phase 5 Runtime Verification And Current Status

### Runtime Verification

- Restarted backend and frontend with `scripts\stop_all.ps1` and `scripts\start_all.ps1`.
- Backend health endpoint returned `{"status":"ok","mode":"local"}`.
- Streamlit frontend returned HTTP `200`.
- In-app browser smoke check loaded `http://127.0.0.1:8501/` with no `Traceback`, `ImportError`, or `ModuleNotFoundError`.

### Current Operator Flow

- Use `Find Leads` to start a run.
- Review run results on the same page or open `Review Leads`.
- In `Review Leads`, single approval still works as before.
- New Phase 5 batch approval is available for records labeled `Ready to contact`.
- Batch approval requires explicit confirmation and does not send outreach.
- Suggested messages remain drafts; the new `Copy Message` control only copies text.
- Use `Export` with `Export this run only` for fresh sales action files.

### Current Test Result

- `test_system.py`: passed.
- `pytest`: `38 passed`.

## 2026-05-15 - Backend Reliability And Regression Test Suite

### Purpose

Added a dedicated backend reliability test plan and organized regression tests to prove the local research system works without secret leaks, duplicate exports, broken run state, unsafe sales wording, or accidental live-provider calls in the default suite.

### Files Added

- `tests/BACKEND_TEST_PLAN.md`
- `tests/backend_test_utils.py`
- `tests/test_config_and_secrets.py`
- `tests/test_run_lifecycle.py`
- `tests/test_task_queue.py`
- `tests/test_execution_flow.py`
- `tests/test_result_quality.py`
- `tests/test_deduplication_and_memory.py`
- `tests/test_cooldown_rules.py`
- `tests/test_review_actions.py`
- `tests/test_export_flow.py`
- `tests/test_usage_and_budget_limits.py`
- `tests/test_error_handling.py`
- `tests/test_user_facing_output.py`
- `tests/test_end_to_end_backend_flow.py`
- `scripts/run_backend_tests.ps1`

### Coverage Added

- Config loading, provider key detection, masking, and `.env` safety.
- Run creation, latest-run lookup, status transitions, progress, and checkpoints.
- Search task creation, duplicate prevention, retry/cooldown skipping, priority, and quality scoring.
- Controlled execution state, partial result checkpointing, item skip behavior, and existing-record reuse.
- Quality gates for contact route, wrong-market rows, article/listicle-style rejects, generic names, invalid phone/email, and plain-English output.
- Deduplication, canonical merge upgrades, duplicate child export blocking, manual rejection preservation, archive preservation, and do-not-export preservation.
- Cooldown reuse, temporary recoverable cooldowns, permanent skips, cooldown clearing, Tier 1 freshness checks, and yield rejection breakdowns.
- Review actions for approve, reject, save-for-later, archive, and do-not-export workflow visibility.
- Export preview, current-run-only selection, never-exported and updated scopes, selected records, explicit re-export guard, export marking, file naming, and sales-action columns.
- Provider usage accounting, run/day/task/month limits, monthly soft/hard budget behavior, repeated-query blocking, timeout/rate-limit recording, and secret-safe errors.
- End-to-end mocked backend flow from run/task setup through mocked provider accounting, save/reject/reuse/merge/review/export verification.

### Bugs Or Test Assumptions Found

- New fixture domains originally reused one canonical row because the test helper used the same default phone and company name. Fixed the test helper to derive unique names and phone numbers from the domain.
- Export/review tests were using `update_lead_fields` to change the base `status` column. Updated tests to use the existing `update_lead_status` path where status changes are intended.
- No product behavior was changed in this phase.

### Test Results

New backend slice:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_config_and_secrets.py tests\test_run_lifecycle.py tests\test_task_queue.py tests\test_execution_flow.py tests\test_result_quality.py tests\test_deduplication_and_memory.py tests\test_cooldown_rules.py tests\test_review_actions.py tests\test_export_flow.py tests\test_usage_and_budget_limits.py tests\test_error_handling.py tests\test_user_facing_output.py tests\test_end_to_end_backend_flow.py -q
```

Result:

```text
56 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q
```

Result:

```text
178 passed
```

### Runner Script

Added `scripts\run_backend_tests.ps1`.

It runs:

```powershell
.\.venv\Scripts\python.exe test_system.py
.\.venv\Scripts\python.exe -m pytest -q --basetemp .tmp\backend-tests\pytest
```

The script syntax was validated. It was not executed here because this machine's `.venv\Scripts\python.exe` is still tied to a missing base Python install. The tests above were run with the bundled Codex Python plus project site-packages.

### Known Gaps

- Default tests remain mocked/local only. Live Brave smoke tests stay separate under `scripts/` and require an explicit command.
- `.pytest_cache` is not writable in this environment, so pytest reports cache warnings; this does not affect pass/fail results.
- Frontend and backend server state was not changed by this backend-test-only phase.

## 2026-05-15 - Phase 4 Rejection-Reason-Aware Cooldown Tiers

### Purpose

Added rejection-reason-aware domain cooldowns so recoverable rejects can be retried on the right schedule while unrecoverable sources are not repeatedly researched. This keeps Brave/API budget focused on domains that can realistically improve.

### Backend Changes

Updated `app/core/database.py`:

- Added canonical rejection reason handling for:
  - `no_contact_path`
  - `weak_confidence`
  - `low_quality_score`
  - `wrong_location`
  - `wrong_country`
  - `aggregator`
  - `article_or_blog`
  - `dead_website`
  - `tier_1_exported`
  - `unknown`
- Added tiered cooldown behavior:
  - `no_contact_path`: 14 days
  - `weak_confidence`: 30 days
  - `low_quality_score`: 30 days
  - `dead_website`: 60 days
  - `tier_1_exported`: 60 days, low-effort freshness check only
  - `wrong_location`, `wrong_country`, `aggregator`, `article_or_blog`: permanent skip
- Preserved legacy incomplete-data retry behavior where older tests and flows expect lightweight recheck wording.
- Ensured manual blocks, archived leads, and `do_not_export` decisions remain highest-priority skips.

Updated `app/services/autonomous_research_runner.py`:

- Added low-effort freshness-check handling for expired `tier_1_exported` cooldowns.
- Avoids a full deep research run for exported Tier 1 domains unless freshness warrants it.

Updated `app/services/memory_service.py`, `app/ui/streamlit_app.py`, and `frontend/src/main.jsx`:

- Memory views now show `rejection_reason`.
- Added permanent-skip filtering support for domain memory.

Updated `app/services/lead_yield_report_service.py`:

- Added `rejection_breakdown` so yield reports show rejection counts by canonical reason.
- Included the breakdown in CSV and Markdown yield exports.

### Tests Added

Added `tests/test_cooldown_tiers.py` covering:

- Permanent skip for `wrong_country`.
- `no_contact_path` requeues after 14 days.
- `no_contact_path` remains skipped before 14 days.
- Permanent skip for `aggregator`.
- `tier_1_exported` requeues as low-effort only after 60 days.
- Yield report rejection breakdown counts canonical reasons.

### Test Results

Targeted cooldown tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_cooldown_tiers.py -q
```

Result:

```text
6 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q
```

Result:

```text
122 passed
```

Frontend build:

```powershell
npm.cmd run build
```

Result:

```text
vite build completed successfully
```

### Known Notes

- `.venv\Scripts\python.exe` is still broken on this machine, so tests were run with the bundled Codex Python plus the project `.venv\Lib\site-packages`.
- Pytest reports cache write warnings because `.pytest_cache` is not writable in this environment; tests still passed.

## 2026-05-15 - Improvement Plan Phase 2: New Content Detection Signal

### Purpose

Added a reactivation signal for leads that show newly observed launch/register-interest style pages after a prior research pass. This helps prioritize companies that may have just launched a project, opened a pre-launch inquiry path, or added new off-plan/register-interest content.

### What Changed

- Added `app/agents/trigger_detection_agent.py`.
- Added `TriggerDetectionAgent.detect_new_content(lead_id, current_pages)`.
- Added new-content URL matching for:
  - `new-launch`
  - `register-interest`
  - `new-project`
  - `off-plan`
  - `pre-launch`
  - `coming-soon`
- First visits do not trigger reactivation because there is no prior snapshot to compare against.
- If a matching page is new compared with the prior snapshot, the system adds trigger type `new_project_content_detected`.
- `AccountIntelligenceAgent` now passes reactivation triggers into the account intelligence flow before ICP/tier/confidence scoring.
- When a reactivation is detected, the lead is marked `reactivated_hot = true` and an activity log records the specific new URLs.

### Database Changes

- Added safe migration column `leads.reactivated_hot INTEGER DEFAULT 0`.
- Added safe migration column `lead_evidence.pages_observed TEXT DEFAULT '[]'`.
- Added `pages_observed` to `EvidenceRecord`.
- Added page-snapshot evidence rows with field name `pages_observed_snapshot`.
- Existing evidence saving still works, but each intelligence pass now stores the latest pages observed snapshot for the next comparison.

### UI Changes

- Streamlit Intel tab now shows a `🔥 Reactivated` metric and badge message when hot reactivated leads exist.
- Selected account intelligence detail shows a `🔥 Reactivated Hot` badge for flagged leads.
- Review page now has a `Reactivated Hot` priority filter.
- Review queues sort `reactivated_hot` leads to the top.
- Legacy Review tab also includes `Reactivated Hot` as a lead-group filter.

### Yield Report

- Added `reactivated_hot_count` to the run yield report, CSV, and markdown output.

### Tests Added

- `tests/test_trigger_detection_agent.py`
  - No launch page added returns false.
  - New `new-project` URL after prior snapshot returns true.
  - Already-seen launch URL returns false.
  - First visit returns false.
  - Account intelligence integration marks `reactivated_hot` and saves `new_project_content_detected`.

### Test Results

Focused trigger tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_trigger_detection_agent.py -q
```

Result:

```text
5 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q
```

Result:

```text
110 passed
```

Frontend build smoke:

```powershell
npm.cmd run build
```

Run from:

```text
frontend
```

Result:

```text
vite build completed successfully.
```

Note: pytest passed, but the local `.pytest_cache` directory still produced a Windows access warning when pytest tried to update cache files. This did not fail the suite.

### Known Limitations

- New-content detection compares URL snapshots, not full page body diffs.
- It only flags the configured launch-style URL substrings.
- The flag is set when new content is detected and is not automatically cleared by this phase.

## 2026-05-15 - Improvement Plan Phase 3: Meta Ad Library Active Spend Check

### Purpose

Added a targeted, best-effort Meta Ad Library signal for already strong leads. The goal is to identify companies that appear to be actively running Facebook/Instagram ads from the public Meta Ad Library, without logging in, scraping ad creative, collecting targeting details, or extracting personal data.

### What Changed

- Added `app/agents/meta_ad_check_agent.py`.
- Added `MetaAdCheckAgent.check_active_ads(company_name, country_code)`.
- Builds public Meta Ad Library URLs in this form:
  - `https://www.facebook.com/ads/library/?q=[company]&country=[country]&active_status=active&ad_type=all`
- Country handling maps:
  - UAE / United Arab Emirates -> `AE`
  - India -> `IN`
  - United States / USA / US -> `US`
- Uses Playwright Chromium headless with a maximum 30-second timeout.
- Waits briefly after page load, then checks for visible public ad-result card signals.
- Records only:
  - `active_ads_found`
  - `ad_count_estimate`
  - `check_url`
  - `checked_at`
- If timeout or page failure occurs, the check logs the issue and returns `active_ads_found = false` without raising.

### Targeting And Cooldown

- Meta checks are only triggered from `AccountIntelligenceAgent` when:
  - the lead is Tier 1 or Tier 2 after account-intelligence scoring, and
  - the lead reached effort level 4 or higher.
- Added `visited_domains.meta_ad_checked_at`.
- Added `visited_domains.meta_ad_active`.
- A domain is checked at most once per 30 days.
- If the domain is inside the 30-day cooldown, the agent reuses the stored result and skips Playwright entirely.

### Scoring And Triggers

- Active Meta ads add trigger type `currently_running_meta_ads`.
- `AccountIntelligenceService.score_icp()` adds a named `currently_running_meta_ads` +10 ICP bonus when that trigger is present.
- `ScoringService` also recognizes the same named trigger and adds a +10 scoring breakdown item.
- The bonus is named in the score breakdown so it can be inspected later.

### Evidence Storage

- Added safe migration column `lead_evidence.evidence_type`.
- Meta check results are stored in `lead_evidence` with:
  - `field_name = meta_ad_check`
  - `evidence_type = meta_ad_check`
  - public check URL as `source_url`
  - a plain boolean/count summary only.

### UI Changes

- Streamlit Intel tab now shows the Meta Ad Library check result above trigger evidence:
  - `✅ Active Meta Ads Found`
  - `— No active ads detected`
- The Meta check URL is shown as a clickable link so the operator can verify manually.

### Tests Added

- `tests/test_meta_ad_check_agent.py`
  - Mock visible ad cards -> active ads found.
  - Mock no ad cards -> no active ads found.
  - Mock timeout -> returns false without raising.
  - Check URL contains URL-encoded company name and country code.
  - 30-day cooldown skips the Playwright call.
  - `ScoringService` adds the named `currently_running_meta_ads` bonus.

### Test Results

Focused Meta tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_meta_ad_check_agent.py -q
```

Result:

```text
6 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q
```

Result:

```text
116 passed
```

Frontend build smoke:

```powershell
npm.cmd run build
```

Run from:

```text
frontend
```

Result:

```text
vite build completed successfully.
```

Note: pytest passed, but the local `.pytest_cache` directory still produced a Windows access warning when pytest tried to update cache files. This did not fail the suite.

### Known Limitations

- This is a public presence check only. It does not extract ad creative, targeting, spend, or account/profile data.
- Meta can change Ad Library DOM structure; the check is best-effort and safe-fails to no active-ad signal.
- The 30-day cooldown stores only active/inactive state and last check date at the domain level.

## 2026-05-15 - Improvement Plan Phase 1: Portal Seed Discovery Layer

### Purpose

Added a zero-Brave-credit portal seed layer for direct developer/agency discovery. This gives the runner extra public business candidates from approved real-estate portal pages while keeping Brave as the only live search API provider and keeping all existing verification, contact validation, memory, dedupe, budget, and export gates unchanged.

### What Changed

- Added `app/agents/portal_seed_agent.py`.
- Added approved portal seed mappings:
  - UAE: Property Finder new projects, Bayut developers.
  - India: 99acres builders, MagicBricks developers.
- Unsupported countries now return an empty seed list and log a skip reason.
- Portal pages are fetched with Playwright Chromium in headless mode, with a 30-second timeout.
- The existing `SecurityGuard.assert_public_page_allowed()` is called before visiting portal pages and before returning extracted official website URLs.
- Extracted seed records include:
  - `company_name`
  - `official_website_url`
  - `source_portal_url`
  - `country`
  - `city`
  - `source_type = portal_seed`
- Seeds without an official website URL are retained by the agent as unresolved hints, but the current runner only deep-processes seeds that already expose an official website URL. This avoids exporting portal/listing pages as leads.

### Runner Integration

- `AutonomousResearchRunner` now calls the portal seed agent once per run using query memory label `portal_seed:[country]:[city/all]`.
- Portal seed candidates are appended to the same candidate processing queue as search results.
- Portal seed candidates still go through:
  - Level 1 candidate check
  - official website verification
  - contact discovery
  - validation
  - strict quality filter
  - dedupe/canonical merge logic
  - export eligibility checks
- Portal seed discovery does not increment Brave request usage.
- Duplicate portal seeds across multiple portals are deduped by company plus official website URL.

### Database And Reporting

- Added safe migration column `source_type` to `visited_domains`.
- Added safe migration column `source_type` to `leads`.
- `LeadCreate` and `CandidateURL` now carry `source_type`.
- `mark_domain_visited()` records the candidate source type.
- Memory/History now shows the source type for researched domains.
- Run Yield Report now includes `portal_seed_count`.

### UI Visibility

- React Memory page now shows `Source Type` in the researched domains table.
- Streamlit Memory page now includes `source_type` for researched domains.

### Tests Added

- `tests/test_portal_seed_agent.py`
  - Extracts three fake UAE portal developers.
  - Unsupported country returns an empty list.
  - Company without official URL is retained as unresolved seed.
  - Domain memory persists `source_type = portal_seed`.
  - Yield report counts portal seed domains.

### Test Results

Focused portal seed tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_portal_seed_agent.py -q
```

Result:

```text
5 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q
```

Result:

```text
105 passed
```

Note: pytest passed, but the local `.pytest_cache` directory produced a Windows access warning when pytest tried to update cache files. This did not fail the suite.

Frontend build smoke:

```powershell
npm.cmd run build
```

Run from:

```text
frontend
```

Result:

```text
vite build completed successfully.
```

### Known Limitations

- The current runner does not spend Brave requests to resolve portal seeds that lack an official website URL. Those are kept at the agent level for future targeted resolution.
- Portal seed support is intentionally limited to the approved UAE and India portal mappings in this phase.
- Portal seeds are discovery hints only. They are not exported unless the normal verification/contact/quality gates pass.

## 2026-05-15 - Sales Action Export Quality Guard

### Purpose

The Sales Action export was readable, but it could still include records that were unsafe for manual outreach:

- Records from the wrong market/run, such as Australia rows in a Dubai/UAE run export.
- Emails from unrelated domains, such as government/authority domains.
- Cross-domain emails that might be related but need manual verification.
- Over-generous `Ready to contact` labels when contact details or target fit were questionable.

### Backend Changes

Updated `app/services/export_service.py`:

- Added computed contact trust:
  - `trusted`
  - `review_needed`
  - `untrusted`
- Same-domain business emails can be trusted.
- Official contact forms, inquiry forms, WhatsApp, and validated phones can be trusted when sourced from the official site.
- Cross-domain emails found on the official site become `review_needed` unless a related domain is explicitly verified.
- Government/authority/education style email domains are treated as `untrusted` for sales outreach.
- Questionable contact details now force `Review before contact`.
- Untrusted contacts are excluded from Sales Action exports.
- `Good adjacent fit` no longer becomes `Ready to contact`; it requires review.
- Developer/project language in `Why This Is A Good Lead` is only used when developer/project signals exist.

Updated `app/agents/export_agent.py`:

- Added selected-run market guard for `current_run_only` exports.
- Sales Action export now rejects clear country/city mismatches against the selected run.
- Export summary now includes:
  - `skipped_wrong_market`
  - `skipped_bad_contact`
- Final quality check now blocks untrusted selected contact methods.

### Test Coverage Added

Added/updated tests for:

- Dubai/UAE current-run export excludes Australia/Adelaide records.
- Unrelated government email is untrusted.
- Cross-domain email becomes `Review before contact`.
- Same-domain email can be `Ready to contact`.
- Official contact form can be `Ready to contact`.
- Corporate/general contact warning prevents `Ready to contact`.
- Sales Action export excludes wrong-market and bad-contact rows.
- Export summary reports wrong-market and bad-contact skip counts.

### QA Sample Export

Generated:

```text
exports\qa_sales_action_export_quality.csv
```

QA result:

```text
exported: 2
skipped_wrong_market: 1
skipped_bad_contact: 1
Trusted Dubai Developer: Ready to contact
Cross Domain Review: Review before contact
```

### Test Results

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed
```

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest
```

Result:

```text
100 passed
```

## 2026-05-15 - Frontend Reload Fetch Error Fix

### Issue

The React dashboard showed:

```text
Could not load data: Failed to fetch
```

This happened because the React frontend on port `5173` was still running, but the FastAPI backend on port `8000` was not listening anymore. The browser was loading the UI shell correctly, then failing when it tried to fetch runs/Brave status from the backend.

### Fix

Updated `frontend/src/api.js`:

- GET requests now retry briefly when the backend is still starting.
- Network fetch failures now show a clear backend-specific message instead of the raw browser `Failed to fetch`.
- POST actions are not retried automatically, so starting runs or review actions cannot accidentally duplicate work.

Runtime:

- Restarted FastAPI backend on `http://127.0.0.1:8000`.
- Restarted React frontend preview on `http://127.0.0.1:5173`.

### Verification

- Backend health returned `{"status":"ok","mode":"local"}`.
- React dashboard loaded in the browser after reload.
- No `Could not load data`, `Failed to fetch`, or console errors were visible.
- Frontend E2E smoke passed.

Commands:

```powershell
npm.cmd run build
npm.cmd run test:e2e
```

Result:

```text
React dashboard E2E smoke passed.
```

## 2026-05-15 - Frontend Country/City Flow And Live Brave QA

### What Changed

- Expanded the React dashboard market selector with a larger country/city catalog across UAE, India, US, UK, Canada, Australia, GCC, Europe, Asia, Latin America, and Africa.
- Fixed the dependent city dropdown:
  - changing country now resets the city to that country’s default market;
  - India defaults to Mumbai and includes Pune;
  - United States defaults to New York City;
  - United Arab Emirates defaults to Dubai and includes Dubai area options.
- Replaced fragile number inputs in the React Find Leads page with numeric text inputs so manual edits and browser automation both work reliably.
- Added automatic polling on the Find Leads page after a run starts. Saved partial/final records now appear on the same page without needing to visit Export or manually refresh.
- Fixed current-run result visibility for memory-reused/cooldown records:
  - reused existing records are now read from run item checkpoints and shown in current-run results;
  - this does not change fresh-only export rules.
- Improved company-name display cleanup:
  - handle-like names such as `@Off_Plan_` now fall back to domain brand text like `Off Plan Properties`;
  - split domain brands like `off-planproperties.ae` into readable names.
- Cleaned sales-facing messages so internal trigger labels such as `register_interest_path` do not appear in the final table.

### Purpose

The Find Leads workflow should now feel predictable to a non-technical operator:

1. Choose a country.
2. City choices update immediately.
3. Start a small Brave-backed run.
4. Watch usable records appear in `Results from this run`.
5. Review/export current-run records without seeing unrelated old data by default.

### Live QA Result

Performed a real frontend run from the React UI:

- Run ID: `37`
- Market: United Arab Emirates / Dubai
- Max Brave requests: `3`
- Brave requests actually used: `1`
- Brave HTTP status: `200`
- Estimated run cost: `$0.005`
- Current-run results shown on the Find Leads page without manual refresh: yes
- Usable rows shown included:
  - `Offplan Dubai` with website contact form
  - `GRD Off Plan Dubai` with business email/contact page
  - `OPR` reused from memory with phone/contact page
- Cooldown/memory rows displayed as usable existing records, not skip-only rows.

The live test run was stopped after proving the output, to avoid extra API usage.

### Test Results

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed
```

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest
```

Result:

```text
100 passed, 1 cache warning
```

```powershell
npm.cmd run test:e2e
```

Result:

```text
React dashboard E2E smoke passed.
```

### Current Running Services

- Backend: `http://127.0.0.1:8000`
- Frontend: `http://127.0.0.1:5173`

## 2026-05-15 - Review Approval Toast

### What Changed

- Added a small success popup on the React `Review Leads` page.
- When a lead is approved, the UI now:
  - saves the approval through the backend;
  - refreshes the review queue;
  - removes the approved lead from `Needs Review`;
  - briefly shows `Approved` in a green toast.

### Purpose

The operator gets immediate visual confirmation that the approve action worked without needing to infer it from the table refresh.

## 2026-05-15 - Review Approve All Control

### What Changed

- Added `Approve All` at the top of the React `Review Leads` queue.
- The batch action approves every lead currently visible in `Needs Review`.
- While the batch is running:
  - row-level approve/reject/save-for-later buttons are disabled;
  - a full-screen loading overlay says `Approving all leads...`.
- When complete, the review queue reloads and a green popup shows how many leads were approved.

### Purpose

This avoids approving each lead manually when the current review queue is already acceptable, while still keeping the action manual and user-triggered.

### Test Result

```powershell
npm.cmd run test:e2e
```

Result:

```text
React dashboard E2E smoke passed.
```

## 2026-05-15 - Phase 17 React Dashboard Replacement Preview

### Purpose

Phase 17 adds a separate React/Vite dashboard preview against the FastAPI control contract. This does not replace Streamlit yet and does not change lead discovery, Brave API usage, memory, dedupe, scoring, export rules, private-data rules, or outreach behavior.

The goal is to prove another frontend can operate the app through FastAPI without reverse-engineering Streamlit internals.

### Files Added / Changed

Added:

- `frontend/package.json`
- `frontend/index.html`
- `frontend/src/api.js`
- `frontend/src/main.jsx`
- `frontend/src/styles.css`
- `frontend/tests/e2e.mjs`
- `scripts/start_react_frontend.ps1`
- `tests/test_phase17_react_frontend.py`

Updated:

- `app/main.py`
- `README.md`
- `.gitignore`
- `WORKLOG.md`

### React Dashboard Pages

The React preview includes:

- Dashboard
- Find Leads
- Review Leads
- Export
- Runs
- Memory
- Settings

The default user flow is:

1. Open Dashboard for high-level state.
2. Use Find Leads to create a run, create a plan, start a background run, and read current-run results.
3. Use Review Leads to approve/reject/save for later.
4. Use Export with `Export this run only` by default.
5. Use Runs for run history and yield summary.
6. Use Memory for historical visibility.
7. Use Settings for provider budget/status visibility without showing the API key.

### FastAPI Contract Usage

The React preview calls these FastAPI endpoints:

- `GET /health`
- `GET /system/check`
- `GET /brave/status`
- `GET /runs`
- `POST /runs`
- `POST /runs/{run_id}/plan`
- `POST /runs/{run_id}/start`
- `GET /runs/{run_id}/job/progress`
- `GET /runs/{run_id}/results`
- `GET /runs/{run_id}/yield-report`
- `GET /review/queue`
- `POST /leads/{lead_id}/review-action`
- `POST /exports/preview`
- `POST /exports/generate`
- `POST /memory`

The React app uses `VITE_API_BASE_URL` and defaults to `http://127.0.0.1:8000`.

### CORS

Added narrow local CORS support in `app/main.py` for:

- `http://127.0.0.1:5173`
- `http://localhost:5173`
- `http://127.0.0.1:5174`
- `http://localhost:5174`

This is needed because the React preview runs on a different local port than FastAPI.

### Safety / Leakage Rules Preserved

The React preview:

- Defaults export scope to `current_run_only`.
- Does not show old records before a run is started or explicitly selected.
- Does not display `API key configured`, masked Brave key values, or the real key.
- Does not include raw technical fields in the default sales table:
  - `validation_status`
  - `contact_path_quality`
  - confidence fields
  - raw score/debug JSON
- Does not add any outreach sending feature.
- Keeps all outreach content as manual draft/copy behavior only.

### React Start Commands

Install dependencies:

```powershell
cd frontend
npm.cmd install
```

Run the stable preview server:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_react_frontend.ps1
```

React preview URL:

```text
http://127.0.0.1:5173
```

Hot-reload development mode:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_react_frontend.ps1 -Mode dev
```

### Browser / Frontend Verification

Verified with a mocked local API in the in-app browser:

- Dashboard loaded.
- Start New Lead Run was visible and unique.
- Find Leads started a mocked run and showed only current-run results.
- Mock current-run lead appeared.
- Old lead did not leak into results.
- Technical fields did not appear in the Find Leads table.
- Review approval removed the lead from Needs Review.
- Export default showed `Selected export option: Export this run only`.
- No automatic outreach controls appeared.
- No API key status or masked key appeared in the UI.

The temporary React preview was stopped after verification so the user is not left on a frontend without a live backend.

### Test Results

React build:

```powershell
cd frontend
npm.cmd run build
```

Result:

```text
passed
```

React mocked E2E:

```powershell
cd frontend
npm.cmd run test:e2e
```

Result:

```text
React dashboard E2E smoke passed.
```

Focused Phase 17 pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_phase17_react_frontend.py -q
```

Result:

```text
10 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest
```

Result:

```text
99 passed, 1 warning
```

### Known Limitations

- Streamlit remains the primary production UI until the React dashboard has a live acceptance run against the real backend.
- The local `.venv` is still tied to a missing base Python install on this machine. Use:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\recreate_venv.ps1
```

- The React preview is separate from `scripts\start_all.ps1`; use `scripts\start_react_frontend.ps1` to run it.

## 2026-05-15 - Phase 14 Overnight Scheduler Sessions

### Purpose

Phase 14 adds controlled overnight session support without changing discovery, Brave routing, dedupe, quality gates, or outreach behavior. The goal is to let Windows Task Scheduler launch a bounded local session after hours, save progress continuously through the existing scheduler/runner, write a yield report, and exit.

### Files Changed

- `app/services/overnight_scheduler_service.py`
- `scripts/run_overnight_session.py`
- `scripts/register_overnight_task.ps1`
- `app/ui/streamlit_app.py`
- `tests/test_phase14_overnight_scheduler.py`
- `README.md`
- `WORKLOG.md`

### Backend Flow

`OvernightSessionProfile`
- Defines the safe one-shot profile:
  - target records
  - max runtime
  - max tasks
  - max records/items
  - max failures
  - max provider requests
  - skip unchanged records
  - skip previously exported records
  - current-run-only export scope
- Caps effective scheduler tasks by `max_provider_requests_per_session`, so an overnight session cannot burn through search credits by accident.

`apply_overnight_profile(...)`
- Saves the profile into the existing `scheduler_state`.
- Enables the scheduler.
- Keeps existing scheduler behavior:
  - queue-driven tasks
  - checkpointing
  - dedupe memory
  - skipped unchanged/exported records
  - target reached behavior
  - failure limit behavior

`run_overnight_session(...)`
- Starts or resumes exactly one scheduler session.
- Uses `ResearchScheduler`, which uses the existing `AutonomousResearchRunner`.
- Saves a run yield report after the session:
  - `exports/run_yield_report_run_[run_id]_[date].csv`
  - `exports/run_yield_report_run_[run_id]_[date].md`
- Returns session status, run ID, scheduler state, yield report, and yield report paths.

### Scripts

`scripts/run_overnight_session.py`
- Runs one bounded scheduler session and exits.
- Loads `.env`.
- Prints:
  - target records
  - max runtime
  - max tasks
  - max items
  - estimated provider cost ceiling
  - run ID
  - tasks completed
  - items reviewed
  - export-ready records
  - duplicates skipped
  - failures/timeouts
  - yield report paths
- Sends no outreach.

`scripts/register_overnight_task.ps1`
- Registers a Windows Task Scheduler job.
- Default schedule: daily at `22:00`.
- Runs `scripts\run_overnight_session.py`.
- Uses `MultipleInstances IgnoreNew` so overlapping overnight sessions are not started.
- Applies a Windows execution time limit slightly above the configured runtime.
- Does not run a 24/7 loop.

### UI

Updated the existing Scheduler tab with an `Overnight one-shot scheduling` expander:

- Shows the Windows Task Scheduler command.
- Explains that each launch uses existing budgets, checkpoints, queue memory, dedupe, and fresh-only rules.
- Keeps advanced scheduler operations in the same tab.

### README

Added `Overnight Scheduled Sessions` documentation:

- Manual one-shot run command:

```powershell
.\.venv\Scripts\python.exe scripts\run_overnight_session.py
```

- Windows Task Scheduler registration command:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_overnight_task.ps1 -At 22:00
```

- Clarifies:
  - every scheduled launch is one bounded session only
  - existing budgets and checkpoints stay active
  - the effective task cap is limited by provider request cap
  - no email, WhatsApp, DMs, forms, or other outreach is sent

### Tests Added

Added `tests/test_phase14_overnight_scheduler.py`:

- Overnight profile applies safe scheduler limits.
- Overnight session passes bounded limits into the runner.
- Yield report files are saved after a scheduled session.
- Target-reached state prevents unnecessary runner work.
- Resumed scheduled session processes pending tasks without repeating completed tasks.
- Current-run export stays fresh-only and excludes old unchanged exported records.
- Windows Task Scheduler scripts are one-shot and documented.

### Test Results

Focused Phase 14 tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_phase14_overnight_scheduler.py -q
```

Result:

```text
6 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest
```

Result:

```text
79 passed
```

One pytest cache warning appeared because `.pytest_cache` could not be written in this desktop sandbox. It did not affect test execution.

### Known Limits

- This phase does not add new discovery sources.
- This phase does not add a 24/7 daemon.
- Windows Task Scheduler registration must be run by the user on the local Windows machine.
- Existing Brave/API environment budgets remain the source of truth for provider spending.

## 2026-05-15 - Phase 15 Operator Speed Improvements

### Purpose

Phase 15 improves manual review speed and sales-draft handling without adding outreach automation. The app still only creates drafts and copy controls; it does not send email, WhatsApp, DMs, forms, connection requests, comments, or any other outreach.

### Files Changed

- `app/services/operator_speed_service.py`
- `app/ui/streamlit_app.py`
- `tests/test_phase15_operator_speed.py`
- `tests/test_streamlit_app_smoke.py`
- `WORKLOG.md`

### Operator Speed Service

Added `app/services/operator_speed_service.py` to keep review-speed rules testable outside Streamlit.

Functions:

- `tier_heatmap_summary(records)`
  - Counts Tier 1, Tier 2, Needs Review, Rejected, and Export Ready records.
  - Excludes rejected, archived, duplicate child, and do-not-export records from active Tier 1/Tier 2 counts.

- `eligible_batch_approval_records(records)`
  - Returns only records that are safe for batch approval.
  - Requirements:
    - active canonical record
    - `status = needs_review`
    - `lead_tier = Tier 1: Contact immediately`
    - verified or partially verified
    - valid contact path
    - plain sales usefulness is `Ready to contact`
  - Excludes Tier 2, medium/weak contact paths, weak validation, approved records, duplicate child rows, archived rows, and do-not-export rows.

- `draft_builder_rows(records)`
  - Returns approved Tier 1 records only.
  - Produces plain draft rows:
    - Lead ID
    - Company
    - Website
    - Contact Method
    - Contact Details
    - Why Good
    - What To Check
    - Suggested First Message
  - Does not send anything.

- `review_hotkey_labels(enabled)`
  - Makes hotkey behavior explicit.
  - Hotkey-style controls are disabled by default so review actions cannot fire accidentally.

### UI Changes

Dashboard:

- Added `Lead Tier Heatmap`.
- Shows:
  - Tier 1
  - Tier 2
  - Needs Review
  - Export Ready
  - Rejected
- Added `Draft Builder` CTA.

Review Leads:

- Added `Tier Heatmap` at the top of the review page.
- Batch approval now uses `eligible_batch_approval_records(...)`.
- Batch approval panel now clearly says only Tier 1 ready records are eligible.
- Shows an eligible count preview before batch approval.
- Added `Review hotkeys` expander:
  - `A - Approve`
  - `R - Reject`
  - `S - Save Later`
  - `N - Next`
- Hotkey-style controls are off by default and disabled until the operator explicitly enables them.
- These controls call the same manual review actions and never send outreach.

Draft Builder:

- Added a new navigation page: `Draft Builder`.
- Shows approved Tier 1 records only.
- Provides editable message boxes.
- Provides `Copy Message` buttons only.
- Shows clear note:
  - no emails
  - no DMs
  - no WhatsApp messages
  - no forms
  - no connection requests
  - no comments are sent by this app

### Tests Added / Updated

Added `tests/test_phase15_operator_speed.py`:

- Tier heatmap counts operator priorities.
- Batch approval excludes non-ready records.
- Draft builder returns only approved Tier 1 records.
- Review hotkeys are disabled until explicitly enabled.

Updated `tests/test_streamlit_app_smoke.py`:

- Confirms `Draft Builder` appears in navigation.
- Confirms Tier Heatmap, batch approval service, hotkey controls, and draft builder UI are present.
- Confirms draft builder copy-only/no-send wording is present.

### Test Results

Focused Phase 15 tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_phase15_operator_speed.py tests\test_streamlit_app_smoke.py -q
```

Result:

```text
17 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest
```

Result:

```text
84 passed
```

One pytest cache warning appeared because `.pytest_cache` could not be written in this desktop sandbox. It did not affect test execution.

### Known Limits

- Hotkey-style controls are implemented as explicit opt-in review buttons rather than global keyboard listeners, so they cannot fire accidentally.
- Draft Builder is copy-only. It does not connect to email, WhatsApp, LinkedIn, forms, or any sending channel.

## 2026-05-15 - Phase 16 Database Portability Preparation

### Purpose

Phase 16 prepares the persistence layer for a future PostgreSQL migration without changing the current SQLite database behavior. SQLite remains the active database. No PostgreSQL server, schema migration, discovery logic, export behavior, or lead workflow behavior was added or changed.

### Files Changed

- `app/repositories/__init__.py`
- `app/repositories/sqlite_repositories.py`
- `app/core/db_capabilities.py`
- `tests/test_phase16_database_portability.py`
- `README.md`
- `WORKLOG.md`

### Repository Boundary Added

Added `AppRepositories`, a narrow facade over the existing `app.core.database` functions.

Repository groups:

- `ResearchRunRepository`
  - create/get/latest/list runs
  - progress/checkpoint access
  - pause/resume/stop

- `LeadRepository`
  - lead upsert
  - lead lookup/list
  - full record lookup
  - field updates
  - run assignment
  - export-scope selection

- `SearchTaskRepository`
  - create queue tasks
  - list tasks
  - get next task
  - update task status/stats

- `ExportRepository`
  - list exports
  - create export history records
  - mark lead exported

- `SchedulerRepository`
  - scheduler state
  - scheduler progress
  - scheduler settings/state updates

Purpose:

- Give future PostgreSQL work a clear persistence surface.
- Keep current business logic stable.
- Avoid rewriting the app or changing SQLite behavior now.

Example:

```python
from app.repositories import AppRepositories

repos = AppRepositories(conn)
run_id = repos.runs.create(run_name="Dubai research")
records = repos.leads.full_records()
tasks = repos.search_tasks.list(run_id=run_id)
```

### Database Capability Notes

Added `app/core/db_capabilities.py`.

Functions:

- `get_database_capability_report(conn)`
  - Reports current engine as SQLite.
  - Confirms foreign keys are enabled.
  - Reports current table count.
  - Documents intended local single-operator use.
  - Notes that JSON-like data is stored as encoded text.

- `postgres_migration_checklist()`
  - Documents future migration prerequisites:
    - keep SQLite source-of-truth until repository coverage is complete
    - add PostgreSQL behind repository interfaces
    - replace PRAGMA metadata checks
    - map JSON TEXT to JSONB only after compatibility tests
    - map integer booleans intentionally
    - run lifecycle/queue/memory/dedupe/scheduler/export/UI tests against both engines
    - document rollback/export procedures before changing defaults

### README Update

Added `Database Portability Preparation` section with:

- repository usage example
- repository group descriptions
- capability report usage
- SQLite vs future PostgreSQL notes
- explicit statement that PostgreSQL migration is future work, not current behavior

### Tests Added

Added `tests/test_phase16_database_portability.py`.

Tests cover:

- repository facade can create a run, create task queue entries, upsert/update a lead, update task status, and read progress
- scheduler repository can save settings
- export repository can create export history records
- database capability report describes current SQLite engine
- PostgreSQL checklist explicitly remains future work
- repeated `init_db()` calls are idempotent and preserve key tables

### Test Results

Focused Phase 16 tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_phase16_database_portability.py -q
```

Result:

```text
5 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest
```

Result:

```text
89 passed
```

One pytest cache warning appeared because `.pytest_cache` could not be written in this desktop sandbox. It did not affect test execution.

### Known Limits

- The app still uses SQLite.
- Direct `app.core.database` calls still exist. This phase adds repository boundaries for future migration work but does not refactor the entire codebase.
- PostgreSQL migration remains future work after more repository coverage and dual-engine testing.

## 2026-05-15 - Phase 10: Portal Seed Discovery Without Protected Scraping

### Purpose

Phase 10 adds a controlled portal-seed discovery path for UAE and India markets. It uses existing search APIs only. Portal pages remain hints, not final leads.

### Compliance Scope

- No outreach automation was added.
- No private data collection was added.
- No login use, captcha bypass, stealth behavior, or restricted-source scraping was added.
- Property portal pages are not fetched or scraped by this feature.
- Portal result URLs are never treated as official company websites.
- A portal search result can become a candidate only when the search result title/snippet visibly exposes an official company website.
- The extracted official website must still pass existing official-site verification, contact validation, dedupe, quality gates, manual review, and fresh-only export rules.

### Backend Changes

Updated `app/connectors/smart_web_search_connector.py`:

- Added portal seed domain support for:
  - UAE: `propertyfinder.ae`, `bayut.com`
  - India: `99acres.com`, `housing.com`, `magicbricks.com`, `justdial.com`, `sulekha.com`
- Added `build_portal_seed_queries()` for small market-specific search-API queries.
- Added portal seed expansion from search-result text only:
  - identifies portal search results
  - extracts visible official website URLs from title/snippet
  - rejects portal, social, directory, low-value, or non-official domains
  - adds metadata that the portal page is not exportable
- Kept `_official_site_url()` blocking portal domains.
- Kept search provider results as candidates only, not saved leads.

Updated `app/agents/smart_research_agent.py`:

- Adds a small set of portal seed queries after normal search queries for supported UAE/India markets.

Updated `app/agents/country_research_planner.py`:

- Adds limited portal seed query templates into UAE/India queue planning.
- These templates rotate with normal search tasks and remain subject to existing Brave/Google request budgets, query memory, cooldowns, dedupe, and run limits.

### Documentation

Updated `README.md`:

- Added Portal Seed Discovery section.
- Documented supported portal seed domains.
- Clarified that portal results are source hints only and portal URLs are not exported as company websites.

### Tests Added

Updated `tests/test_smart_web_research.py`:

- Portal seed query builder targets UAE and India only.
- Portal result with visible official website becomes a candidate using the official website.
- Portal result without visible official website is ignored.
- Portal URLs are never treated as official websites.

Updated `test_system.py`:

- Country research planner now asserts UAE/India task queues include limited portal seed queries.

### Targeted Test Result

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_smart_web_research.py --basetemp .tmp\pytest-phase10-smart
```

Result:

```text
11 passed
```

### Regression Test Results

Main system test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp .tmp\pytest-phase10-final
```

Result:

```text
58 passed
```

### Known Limitations

- This phase does not add live portal/API integrations.
- If a search result snippet does not expose an official website, the portal result is skipped.
- Portal evidence is internal source context only; the final lead remains the verified official company website.

## 2026-05-15 - Phase 11: Optional Registry And Authority Verification

### Purpose

Phase 11 adds an optional registry/authority verification layer for real estate markets where public official registry evidence can strengthen confidence. This is a verification layer only. It does not add new live scraping behavior.

### Compliance Scope

- No outreach automation was added.
- No private data collection was added.
- No login scraping, captcha bypass, or restricted-source access was added.
- Registry portals are not scraped by this feature.
- Registry evidence must come from official public downloads/APIs/pages or human-provided official public records.
- If registry data is unavailable, ambiguous, or unsupported, the lead is marked for manual registry review instead of crashing the run.

### Backend Changes

Added `app/services/registry_verification_service.py`:

- Determines supported registry authority family from lead market:
  - UAE: DLD/RERA-style public registry evidence.
  - India: state RERA-style public registry evidence, including MahaRERA, Karnataka RERA, Haryana RERA, Delhi RERA, Telangana RERA, Tamil Nadu RERA, and Gujarat RERA labels.
- Accepts caller-supplied official registry rows.
- Matches by company/brand name and location.
- Requires an official-looking registry source URL for automatic verified status.
- Strong matches set `registry_verification_status = verified`.
- Weak, ambiguous, missing, unsupported, or unavailable checks set manual-review statuses.
- Appends a `lead_evidence` record for registry verification when source evidence exists.

Added `app/agents/registry_verification_agent.py`:

- Thin human-in-the-loop wrapper around the service.
- Logs registry verification activity.

Updated lead storage:

- Added safe migration fields:
  - `registry_verification_status`
  - `registry_authority`
  - `registry_record_name`
  - `registry_record_id`
  - `registry_source_url`
  - `registry_confidence_score`
  - `registry_evidence_snippet`
  - `registry_checked_at`
  - `registry_review_note`

Updated `app/services/scoring_service.py`:

- Verified registry match with confidence >= 85 adds a small `official_registry_match` score component.
- Manual registry review/unavailable status is noted but does not block normal scoring.

Updated `app/services/export_service.py`:

- Internal research export now includes registry status, authority, record ID, source URL, confidence, evidence, review note, and checked time.
- Simplified sales action export remains plain-English and does not include these internal fields.

Updated `app/core/config.py` and `.env.example`:

- Added `REGISTRY_VERIFICATION_ENABLED=false` as an optional guard/config flag.

### Tests Added

Added `tests/test_registry_verification_service.py`:

- Strong official registry match increases website confidence and records evidence.
- Ambiguous/location-mismatched registry match needs manual review and does not upgrade website confidence.
- Unavailable registry rows mark manual registry review without crashing.
- Verified registry evidence adds scoring points.
- Internal research export includes registry fields.

### Targeted Test Result

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_registry_verification_service.py --basetemp .tmp\pytest-phase11-registry
```

Result:

```text
5 passed
```

### Regression Test Results

Main system test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp .tmp\pytest-phase11
```

Result:

```text
63 passed
```

### Known Limitations

- This phase does not implement live DLD/RERA API/download fetching.
- Registry data must be supplied from an approved official public source.
- Unsupported markets are marked for manual registry review.

## 2026-05-15 - Phase 12: Trigger And Opportunity Intelligence Upgrade

### Purpose

Phase 12 improves account intelligence quality using existing collected public evidence only. It strengthens “why now” detection, adds reachability scoring, and adapts objection handling based on observed public tooling.

### Compliance Scope

- No new external data sources were added.
- No outreach automation was added.
- No private data collection was added.
- No login scraping, captcha bypass, or restricted-source access was added.
- Meta Ad Library checks remain unimplemented and out of scope for this phase.
- Outreach messages remain drafts for manual review only.

### Backend Changes

Updated `app/services/account_intelligence_service.py`:

- Expanded trigger detection for:
  - new launch / off-plan / launch campaign signals
  - register-interest paths
  - expression of interest / EOI wording
  - payment-plan language
  - coming-soon or pre-launch language
  - visible CRM/form tooling
  - live chat tooling
  - WhatsApp without structured qualification
- Added `reachability_pre_score()`:
  - Sales/enquiry emails, WhatsApp, valid phone, contact forms, and inquiry forms score higher.
  - Media/PR inboxes are valid public contacts but score lower for sales outreach.
  - Weak/no contact paths reduce the score.
- Added `detect_tooling()`:
  - Detects HubSpot, Salesforce, Zoho, Typeform, Jotform, Calendly, live chat, WhatsApp, forms, and manual contact paths from existing lead/audit/html data.
- Added `objection_context()` and `objection_preloader()`:
  - CRM/tooling evidence changes likely objection and response.
  - Responses position the workflow as qualification/routing support, not replacement of existing CRM, forms, chat, WhatsApp, or sales teams.
- Offer matching now recognizes CRM/form tooling and launch/register-interest signals.
- ICP fit scoring now treats register-interest, EOI, payment-plan, coming-soon, CRM-form, and chat-tooling triggers as stronger signals.

Updated `app/models/account_intelligence.py`:

- Added:
  - `reachability_pre_score`
  - `reachability_summary`
  - `observed_tooling`
  - `objection_context`

Updated lead storage:

- Added safe migration fields:
  - `reachability_pre_score`
  - `reachability_summary`
  - `observed_tooling`
  - `objection_context`

Updated `app/agents/account_intelligence_agent.py`:

- Persists reachability and tooling context after account intelligence generation.

Updated `app/services/export_service.py`:

- Internal research export includes reachability and tooling context.
- Sales-facing exports remain plain-English and do not expose raw technical labels.

### Tests Added

Added `tests/test_phase12_opportunity_intelligence.py`:

- New launch, register-interest, EOI, payment-plan, and coming-soon triggers are detected.
- CRM form tooling changes objection context and likely objection.
- Media/PR email reachability scores lower than sales email and WhatsApp.
- Account intelligence agent saves reachability score, summary, observed tooling, and objection context.

### Targeted Test Result

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_phase12_opportunity_intelligence.py --basetemp .tmp\pytest-phase12-opportunity
```

Result:

```text
4 passed
```

### Regression Test Results

Main system test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp .tmp\pytest-phase12
```

Result:

```text
67 passed
```

### Known Limitations

- Tooling detection is based on visible public page/audit text already collected by the existing pipeline.
- It does not inspect private CRM settings or login-only dashboards.
- It does not verify paid ad activity.

## 2026-05-15 - Phase 13: Smart Memory And Re-Research Rules

### Purpose

Phase 13 makes memory smarter so the app saves search/API budget without permanently hiding useful records. It adds dynamic cooldown policies, stale lead/freshness labels, and update detection for new launch/register-interest signals.

### Compliance Scope

- No new external integrations were added.
- No new collection behavior was added.
- No outreach automation was added.
- No private data access, login use, captcha bypass, or restricted-source access was added.
- Re-research eligibility only changes whether existing public-business records should be checked again.

### Backend Changes

Updated `app/core/database.py`:

- Added dynamic domain cooldown policy:
  - incomplete/no contact path: `incomplete_data_retry_cooldown`, retry after 30 days
  - exported Tier 1 complete lead: `complete_lead_cooldown`, recheck after 60 days
  - wrong location/manual block/archive/do-not-export: no automatic recheck
  - weak rejected source: short weak-source cooldown
- Added lead freshness fields:
  - `freshness_score`
  - `stale_lead_label`
  - `next_research_at`
  - `re_research_reason`
- Added freshness helpers:
  - `calculate_lead_freshness()`
  - `refresh_lead_freshness()`
  - `mark_lead_research_signal()`
- `should_skip_domain()` now allows re-research when:
  - a scheduled `next_research_at` is due
  - a lead is stale after 90+ days without fresh signals
- Updating freshness-only fields no longer marks an exported lead as meaningfully changed. Fresh launch/register-interest signals explicitly mark exported leads as updated.

Updated `app/agents/account_intelligence_agent.py`:

- When account intelligence detects fresh launch/register-interest/EOI/payment-plan triggers, exported leads are marked:
  - `export_status = updated_after_export`
  - `updated_since_last_export = true`
  - `stale_lead_label = Fresh signal`

Updated `app/services/run_visibility_service.py`:

- Adds `Stale, recheck` label for stale records.

Updated `app/services/export_service.py`:

- Internal research export now includes freshness/re-research fields.
- Sales-facing check notes add a plain-English stale-record warning when needed.

Updated `app/models/lead.py`:

- Added freshness/re-research fields to the lead model.

### Tests Added

Added `tests/test_phase13_memory_policy.py`:

- No-contact-path cooldown retries after 30 days.
- Exported Tier 1 cooldown rechecks after 60 days.
- Wrong-location records get no automatic recheck.
- Stale records decay to low freshness and become re-research eligible.
- Fresh launch/register-interest trigger marks exported lead as updated-after-export.
- Freshness fields appear in internal export and sales notes stay plain English.

### Targeted Test Result

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_phase13_memory_policy.py --basetemp .tmp\pytest-phase13-memory
```

Result:

```text
6 passed
```

### Regression Test Results

Main system test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp .tmp\pytest-phase13
```

Result:

```text
73 passed
```

### Known Limitations

- Stale detection uses saved timestamps and known trigger types; it does not independently inspect websites.
- Re-research still respects Brave/API budgets, query memory, cooldowns, and manual block flags.

## 2026-05-15 - Phase 7: Backend Run Jobs And Live Progress

### Purpose

Phase 7 changes run execution from a blocking API request into a background run session. The goal is to keep the operator UI responsive during long Brave-backed research runs while preserving the existing runner, Brave budget limits, memory, dedupe, quality gates, checkpointing, and export rules.

### Backend Changes

Added `app/services/run_job_service.py`:

- Starts a research run in a background thread using a fresh SQLite connection.
- Keeps process-local job state:
  - `queued`
  - `running`
  - `completed`
  - `paused`
  - `stopped_by_user`
  - `failed`
  - `cancel_requested`
- Prevents duplicate active jobs for the same run ID.
- Does not restart already completed runs.
- Supports safe cancellation by marking the run `stopped_by_user`.
- Uses existing durable run/checkpoint tables as the source of truth, so after a backend restart the run can continue from pending tasks instead of repeating completed work.

Updated `app/main.py`:

- `POST /runs/{run_id}/start` now returns immediately with a background job payload.
- Added:
  - `GET /runs/{run_id}/job`
  - `GET /runs/{run_id}/job/progress`
  - `POST /runs/{run_id}/job/cancel`
- `POST /runs/{run_id}/resume` now resumes the DB run state and starts a background job.
- `POST /runs/{run_id}/stop` now requests job cancellation and preserves saved progress.

### Frontend Changes

Updated `app/services/api_client.py`:

- Added API wrappers for job state, job progress, and job cancellation.
- Reduced run-start HTTP timeout because start now returns immediately.

Updated `app/ui/streamlit_app.py`:

- Find Leads now starts runs as background jobs instead of waiting for the full run to finish.
- Current run ID is still stored in session state.
- Results from the current run remain visible on the Find Leads page as saved partial records arrive.
- Run Monitor reads `/runs/{run_id}/job/progress`.
- Active runs show a background job badge and live progress polling message.
- Completed/stopped/failed runs still show the run outcome/yield feedback.

### API Contract Documentation

Updated `README.md`:

- Documented the background job endpoints.
- Documented that `/runs/{run_id}/start` returns immediately.
- Updated future frontend guidance to poll `/runs/{run_id}/job/progress`.

### Tests Added/Updated

- Backend start endpoint now verifies non-blocking job response.
- Backend job state/progress/cancel endpoints are covered.
- Run job service tests cover:
  - background start returns before completion
  - duplicate active jobs are prevented
  - progress remains readable after completion
  - cancellation marks the run stopped without losing checkpoint data
  - completed runs are not started again
- Streamlit smoke tests check background progress UI strings.
- API contract docs tests now expect the Phase 7 job endpoint behavior.

### Known Limitations

- Job state is process-local. Durable progress is still saved in SQLite checkpoints. If the backend restarts, the UI can start/resume the run again and the existing runner should continue from pending work.
- There is no websocket/SSE stream yet. The Streamlit UI uses polling.

### Test Results

Main test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest_phase7
```

Result:

```text
45 passed
```

### Runtime Smoke Check

- Restarted backend and frontend with `scripts\stop_all.ps1` and `scripts\start_all.ps1`.
- Backend health returned `{"status":"ok","mode":"local"}`.
- Streamlit returned HTTP `200`.
- In-app browser loaded `http://127.0.0.1:8501/`.
- Dashboard rendered with no `Traceback`, `ImportError`, `ModuleNotFoundError`, or `NameError`.
- Find Leads rendered with `Step 1: Choose Market` and `Start Lead Run` visible.

## 2026-05-15 - Phase 8: Run-End UX And Local Notifications

### Purpose

Phase 8 makes run completion harder to miss and easier to act on. The app already generated yield reports, but the operator needed a clearer run-end summary that appears immediately after a run completes, pauses, stops, or fails.

### Frontend Changes

Updated `app/ui/streamlit_app.py`:

- Added `maybe_show_run_end_summary()`.
- The run-end summary appears before normal page content until dismissed.
- It shows:
  - records saved
  - usable leads
  - ready/review counts
  - rejected records
  - existing records reused
  - duplicates skipped
  - Brave requests
  - estimated Brave cost
  - recommended next action
- Added direct run-end actions:
  - Review this run
  - Export this run
  - Dismiss summary
- Active/partial results still remain available on Find Leads while Phase 7 background runs continue.

### Local Notification Behavior

Added `app/services/local_notification_service.py`:

- Builds plain-English run completion notices.
- Sanitizes user-facing notification text so raw technical/debug wording does not leak.
- Uses a best-effort local Windows sound when available.
- Safely becomes a no-op when sound support is unavailable.
- Does not send email, WhatsApp, DMs, forms, webhooks, or any external notification.

### Documentation

Updated `README.md`:

- Documented run-end summary behavior.
- Documented that completion notices are local-only toast/sound signals.
- Reconfirmed no outreach or external notifications are sent.

### Tests Added

- Local notification service is safe when `winsound` is unavailable.
- Run completion notices sanitize raw technical/debug wording.
- Plain-English notification text is preserved.
- Streamlit smoke tests check for the run-end summary and local notification hooks.

### Known Limitations

- Notifications are intentionally local-only and best effort.
- There is no persistent OS notification queue.
- Streamlit shows a dismissible summary card rather than a native modal to keep compatibility stable.

### Test Results

Main test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest_phase8
```

Result:

```text
49 passed
```

### Runtime Smoke Check

- Restarted backend and frontend with `scripts\stop_all.ps1` and `scripts\start_all.ps1`.
- Backend health returned `{"status":"ok","mode":"local"}`.
- Streamlit returned HTTP `200`.
- In-app browser loaded `http://127.0.0.1:8501/`.
- Dashboard/run-end area rendered with no `Traceback`, `ImportError`, `ModuleNotFoundError`, or `NameError`.
- Find Leads rendered with `Step 1: Choose Market` and `Start Lead Run` visible.

## 2026-05-15 - Phase 9: Optional Google Custom Search Provider

### Purpose

Phase 9 adds one approved search-API expansion without changing lead discovery rules. Brave remains the primary live discovery provider. Google Custom Search is optional and only used when configured as a metered fallback/secondary provider.

### Compliance Scope

- No outreach automation was added.
- No private data collection was added.
- No login scraping, captcha bypass, or restricted-source access was added.
- Google CSE results are candidate URLs only.
- Candidate URLs still must pass official website verification, contact-path validation, dedupe, quality gates, human review, and fresh-only export rules.

### Backend Changes

Added `app/services/google_cse_search_service.py`:

- Reads Google CSE config from environment variables:
  - `GOOGLE_CSE_ENABLED`
  - `GOOGLE_CSE_API_KEY`
  - `GOOGLE_CSE_ENGINE_ID`
  - request limits, timeout, delay, result count, safe search, language, and estimated cost
- Uses the existing `api_usage` table with provider `google_cse`.
- Enforces:
  - per-run request limit
  - per-day request limit
  - per-task request limit
  - duplicate query memory before a paid request
- Records blocked/skipped calls with `requests_used=0`.
- Records successful/error/rate-limit calls with estimated cost.
- Does not print, log, export, or expose the Google API key.

Updated `app/connectors/smart_web_search_connector.py`:

- Brave remains primary when enabled.
- Google CSE is used only when configured and:
  - Brave is disabled/unavailable, or
  - Brave hits a provider limit/rate limit and Google CSE is configured.
- Google provider output is normalized into `SearchResult` records with provider `google_cse_api_metered`.
- Search results still convert only into `SourceCandidate` objects, not saved leads.

Updated `app/services/discovery_health_service.py`:

- Discovery health now detects Google Custom Search when enabled with both API key and search engine ID.
- If Brave and Google are both configured, Brave is still reported as the active source.
- If only Google CSE is configured, active source is `Google Custom Search API`.

Updated `app/core/config.py` and `.env.example`:

- Added Google CSE environment variables with empty key/engine values.

### Documentation

Updated `README.md`:

- Added Google Custom Search optional fallback setup.
- Documented limits and metering behavior.
- Repeated that Google CSE results are candidate URLs only and never become leads directly.

### Tests Added

Added `tests/test_google_cse_service.py`:

- Missing Google CSE key/engine disables the provider cleanly.
- Google CSE API key masking works.
- One mocked Google CSE call records one usage row and estimated cost.
- API keys are not stored in usage rows.
- Google CSE results do not create leads directly.
- Per-task limit blocks extra calls with `requests_used=0`.
- Repeated query memory blocks a request before the provider is called.
- Smart connector uses Brave as primary when Brave succeeds.
- Smart connector falls back to Google CSE when Brave is limited and Google is configured.
- Discovery health reports Google CSE when configured.

### Known Limitations

- There is no live Google smoke test script yet.
- No Google CSE UI usage panel was added in this phase; usage is tracked internally in `api_usage`.
- Existing Brave UI remains the primary budget panel because Brave is still the default provider.

### Test Results

Targeted provider tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q tests\test_google_cse_service.py --basetemp .tmp\pytest_google_cse
```

Result:

```text
5 passed
```

Main test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest_phase9
```

Result:

```text
54 passed
```

### Runtime Smoke Check

- Restarted backend and frontend with `scripts\stop_all.ps1` and `scripts\start_all.ps1`.
- Backend health returned `{"status":"ok","mode":"local"}`.
- Streamlit returned HTTP `200`.
- In-app browser loaded `http://127.0.0.1:8501/`.
- Dashboard rendered with backend connected and no `Traceback`, `ImportError`, `ModuleNotFoundError`, or `NameError`.

## 2026-05-15 - Phase 6: Future Frontend Replacement Preparation

### Purpose

Phase 6 prepares the project for a future React/Next frontend without replacing Streamlit yet and without changing backend behavior. This phase is documentation and contract stabilization only.

### Files Changed

Updated `README.md`:

- Added `Frontend API Contract`.
- Added endpoint groups for:
  - health and system status
  - Brave usage and cost estimates
  - research run lifecycle
  - search plan creation
  - task queue view
  - run progress and summary
  - current-run results
  - yield report
  - review queue and review actions
  - export preview and generation
  - memory/history and cooldown clearing
- Added example request bodies for:
  - creating a run
  - starting a run
  - review actions
  - export preview/generation
  - memory filters
  - cooldown clearing
- Added supported values for:
  - result filters
  - review actions
  - export scopes
  - export types
- Added `Future React/Next Migration Checklist`.
- Added current API limitations so a future frontend developer does not need to reverse-engineer Streamlit:
  - `/runs/{run_id}/start` is synchronous.
  - this is local single-user with no authentication.
  - export paths are local file paths, not hosted download URLs.
  - Streamlit has local fallbacks, but future UI should use FastAPI endpoints.
  - legacy endpoints still exist but are not the preferred frontend contract.

Added `tests/test_phase6_api_contract_docs.py`:

- Verifies the README contains the frontend API contract.
- Verifies the README includes the key endpoint list.
- Verifies current frontend/API limitations are documented.
- Verifies the migration checklist preserves current-run and manual-outreach assumptions.

### What Did Not Change

- No backend behavior changed.
- No Streamlit UI behavior changed.
- No Brave API/search logic changed.
- No database schema changed.
- No export filtering changed.
- No outreach automation added.
- No new external integrations added.

### Test Results

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest with project-local temp directory:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp=.tmp\pytest-phase6
```

Result:

```text
40 passed
```

Known note:

- Pytest still reports a `.pytest_cache` permission warning on this Windows workspace, but all tests pass.

## 2026-05-15 - Final Post-Phase Verification And Brave Status Leak Hardening

### Purpose

After Phase 6, a full verification pass was run to check the main workflow tests, full pytest suite, backend/frontend health, and UI leak/crash behavior.

### Small Fix Made During Verification

Updated `app/services/brave_search_service.py`:

- Removed `api_key_configured` from the public Brave status and pre-run estimate payloads.
- Removed `masked_api_key` from the public Brave status payload.
- Added neutral `provider_configured` boolean instead.

Updated `app/services/system_check_service.py`:

- System check now uses `provider_configured` instead of `api_key_configured`.

Updated tests:

- `test_system.py`
- `tests/test_backend_api.py`

Reason:

- The UI already hid Brave key status, but `/brave/status` still returned key-related field names. The response now avoids exposing even masked-key or API-key-status fields.

### Verification Results

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp=.tmp\pytest-final-verify-2
```

Result:

```text
40 passed
```

Runtime checks:

- Backend health returned `{"status":"ok","mode":"local"}`.
- Frontend returned HTTP `200`.
- `/brave/status` returned `provider_configured=true` with no `api_key`, `masked_api_key`, `BRAVE_SEARCH_API_KEY`, or `Authorization` terms found.
- In-app browser loaded `http://127.0.0.1:8501/` with no `Traceback`, `ImportError`, `ModuleNotFoundError`, or key-related field names found.

Known note:

- The Windows `.pytest_cache` permission warning still appears during pytest, but tests pass and the configured pytest temp directory works.
- No live Brave search was run during this verification, to avoid spending API requests. Brave behavior remains covered by mocked tests.

## 2026-05-15 - Phase 5: Review Speed and Sales Output Polish

### Purpose

Phase 5 improves the operator workflow after records have already been found. It does not change Brave Search usage, discovery logic, database schema, private-source rules, or outreach behavior. The app still creates drafts only; no email, WhatsApp, DM, form submission, or other outreach is sent automatically.

### UI Changes

Updated `app/ui/streamlit_app.py`:

- Added a guarded `Batch approve ready records` section on the Review Leads page.
- Batch approval only shows records whose plain-English `Lead Usefulness` is `Ready to contact`.
- Batch approval requires an explicit confirmation checkbox before the button is enabled.
- Batch approval calls the existing review API one record at a time, then refreshes the queue so approved records disappear from Needs Review immediately.
- Added a `Copy Message` control beside the selected lead's suggested first message.
- The copy control uses browser clipboard behavior only for the draft text shown on screen. It does not send or submit anything.
- Kept technical fields hidden under Advanced details.

### Sales Output Cleanup

Updated `app/services/export_service.py`:

- Added stronger filtering for technical/lifecycle terms in sales-facing text:
  - `cooldown`
  - `strict quality filter`
  - `validation_status`
  - `contact_path_quality`
  - `email_confidence`
  - `phone_confidence`
  - `export_quality_status`
  - `processing_completion_status`
  - `partial_success`
  - `system_rejected`
  - `duplicate_merged`
  - `raw score`
  - `debug`
- Sales-facing text that contains these terms now falls back to safe plain-English wording.
- Sales Action exports now exclude `Save for later` rows by default, so the action file stays focused on usable records.
- Internal/debug exports are unchanged and still keep diagnostic data separately.

### Tests Added / Updated

Updated `test_system.py`:

- Verifies sales-facing rows do not leak debug/lifecycle terms such as `strict quality filter`, `validation_status`, or `cooldown`.
- Verifies no-contact `Save for later` records are excluded from Sales Action rows by default.

Updated `tests/test_streamlit_app_smoke.py`:

- Verifies the batch approval controls exist.
- Verifies confirmation wording exists.
- Verifies the copy-message control exists and uses browser clipboard behavior.

### Test Results

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest with project-local temp directory:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp=.tmp\pytest-phase5
```

Result:

```text
38 passed
```

Known note:

- Pytest still reports a `.pytest_cache` permission warning on this Windows workspace, but all tests pass.

## 2026-05-15 - Phase 4: Brave Query Intelligence Only

### Purpose

Phase 4 improves discovery quality without changing providers, Brave API limits, lead verification, contact validation, database schema, or export rules. Brave remains the only live discovery provider in this track, and Brave results still become candidate URLs only. They must still pass official website verification, contact discovery, scoring, review, and export quality gates before becoming usable lead records.

### Backend Changes

Updated `app/agents/country_research_planner.py`:

- Replaced the small generic query list with a country-aware query planner.
- Added high-intent query templates focused on public business contact paths:
  - official website contact
  - contact page
  - inquiry/enquiry form
  - register interest
  - WhatsApp sales
  - project marketing company contact
- Added UAE-specific Brave queries for:
  - off-plan developers
  - new launches
  - register-interest pages
  - payment-plan project pages
  - EOI/project interest pages
- Added India-specific queries for:
  - RERA project developers
  - new launch developers
  - luxury project register-interest paths
  - WhatsApp/property consultant searches
- Added USA-specific queries for:
  - luxury brokerages
  - new construction sales
  - high-end realtor teams
  - property development companies
- Added UK-specific queries for:
  - luxury estate agents
  - new builds developers
  - register-interest pages
  - prime property agencies
- Added small market seed-brand query hints used only to create better Brave queries:
  - UAE examples: Emaar, DAMAC, Nakheel, Meraas
  - India examples: Lodha, Godrej Properties, DLF, Prestige
  - USA examples: Compass, Douglas Elliman, Sotheby's International Realty
  - UK examples: Savills, Knight Frank, Foxtons
- Added stronger duplicate-query normalization so near-identical query text is not queued repeatedly.
- Added city/state selection handling so a specific city like Dubai queues Dubai-focused tasks instead of silently rotating all UAE cities.
- Improved area/city phrase formatting so locations like `Downtown Dubai` do not become `Downtown Dubai Dubai`.
- Updated query priority scoring to favor high-intent terms like `official website`, `register interest`, `new launch`, `off plan`, `WhatsApp`, `inquiry`, and `enquiry`.

### Algorithms / Flow

The planner now builds tasks in this order:

1. Resolve the country into a canonical country key.
2. Apply selected state/city filters if the user provided them.
3. Rotate locations for diversity when no specific city is selected.
4. Prioritize target types that match high-ticket real estate intent.
5. Build a de-duplicated template set from:
   - country-specific templates
   - high-intent contact/inquiry templates
   - base real estate templates
   - limited market seed-brand templates
6. Generate `SearchTaskCreate` rows only. No Brave result is saved as a lead directly.
7. Existing metered Brave usage limits and query memory still control actual API spend.

### Tests Added / Updated

Updated `test_system.py`:

- Checks USA planner includes new construction search intent.
- Checks UAE planner includes register-interest, off-plan, and new-launch search intent.
- Checks UAE planner includes limited seed-brand query hints.
- Checks India planner includes RERA and new-launch query intent.
- Checks India planner includes limited seed-brand query hints.
- Checks a city-specific UAE/Dubai plan only creates Dubai tasks and does not include Abu Dhabi queries.
- Existing duplicate-query prevention checks still pass.

### Test Results

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest with project-local temp directory:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest --basetemp=.tmp\pytest-phase4
```

Result:

```text
37 passed
```

Known note:

- Pytest still reports a `.pytest_cache` permission warning on this Windows workspace, but the test suite passes. This is unrelated to Phase 4 logic.

### Runtime Verification

- Restarted backend and frontend with `scripts\stop_all.ps1` and `scripts\start_all.ps1`.
- Backend health endpoint returned `{"status":"ok","mode":"local"}`.
- Streamlit frontend returned HTTP `200`.
- In-app browser smoke check loaded `http://127.0.0.1:8501/` with no `Traceback`, `ImportError`, or `ModuleNotFoundError`.

## 2026-05-15 - Phase 1 Backend API Control Layer

### Purpose

Started the phased API-first improvement plan without changing live lead discovery, Brave usage, validation, scoring, cooldown, dedupe, or export quality logic.

The goal of this phase is to make FastAPI a real local control layer for the existing system so Streamlit, future React/Next UI, scripts, or other local clients can operate core workflow steps through stable endpoints.

### Backend API Added

Updated `app/main.py` with endpoints for:

- System and provider readiness:
  - `GET /system/check`
  - `GET /brave/status`
  - `GET /brave/estimate`
- Run lifecycle:
  - `GET /runs`
  - `POST /runs`
  - `GET /runs/{run_id}`
  - `POST /runs/{run_id}/plan`
  - `GET /runs/{run_id}/tasks`
  - `POST /runs/{run_id}/start`
  - `POST /runs/{run_id}/pause`
  - `POST /runs/{run_id}/resume`
  - `POST /runs/{run_id}/stop`
  - `GET /runs/{run_id}/progress`
  - `GET /runs/{run_id}/summary`
  - `GET /runs/{run_id}/results`
  - `GET /runs/{run_id}/yield-report`
- Review workflow:
  - `GET /review/queue`
  - `POST /leads/{lead_id}/review-action`
- Export workflow:
  - `POST /exports/preview`
  - `POST /exports/generate`
- Memory workflow:
  - `POST /memory`
  - `POST /memory/cooldown/clear`

### Behavior

- API endpoints wrap existing services instead of duplicating logic.
- Run creation and planning use the existing `create_research_run` and `CountryResearchPlanner`.
- Run start uses the existing `AutonomousResearchRunner`.
- Review actions use the existing `HumanReviewAgent`, `set_lead_archive_status`, and `set_lead_do_not_export_status`.
- Export preview/generation uses current export scopes and fresh-only selection rules.
- Memory endpoints expose existing researched domains, task/query history, export history, duplicate merge history, skipped records, and cooldown clearing.
- Run results return both full records and plain sales/action rows for frontend clients.

### Tests Added / Updated

Updated `tests/test_backend_api.py` to cover:

- run creation
- plan creation
- task listing
- current run summary/results
- confirmed start-run wrapper
- review queue refresh after approval
- system check endpoint
- Brave status endpoint
- export preview endpoint
- memory endpoint
- run yield report endpoint

### Test Results

Focused backend API tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_backend_api.py -q --basetemp=.tmp\pytest-api
```

Result:

```text
6 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest with project-local temp directory:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp=.tmp\pytest-all
```

Result:

```text
35 passed
```

### Known Notes

- Start-run API is synchronous in Phase 1 because it wraps the existing local runner directly. This is acceptable for the local control layer; background job behavior can be added later if needed.
- Pytest still warns that `.pytest_cache` cannot be written due Windows file permissions, but tests pass when `--basetemp` points inside `.tmp`.
- Frontend and backend servers were not restarted for this backend-only phase.

## 2026-05-15 - Phase 2 Streamlit Uses FastAPI Control Flow

### Purpose

Implemented Phase 2 of the phased improvement plan: move the main Streamlit operator workflow onto the FastAPI control layer added in Phase 1, while keeping Brave/search/validation/export logic unchanged.

This keeps Streamlit as the current UI but reduces direct coupling between UI pages and backend services. It also prepares the system for a future React/Next frontend because the important operator actions now have API-backed equivalents.

### API Client Added

Expanded `app/services/api_client.py` with wrapper functions for:

- backend/system:
  - `api_system_check`
  - `api_brave_status`
  - `api_brave_estimate`
- run workflow:
  - `api_list_runs`
  - `api_create_run`
  - `api_create_run_plan`
  - `api_start_run`
  - `api_pause_run`
  - `api_resume_run`
  - `api_stop_run`
  - `api_run_detail`
  - `api_run_progress`
  - `api_run_summary`
  - `api_run_results`
  - `api_run_yield_report`
- review workflow:
  - `api_review_queue`
  - `api_review_action`
- export workflow:
  - `api_export_preview`
  - `api_generate_export`
- memory workflow:
  - `api_memory_snapshot`
  - `api_clear_cooldown`

### Streamlit Flow Changes

Updated `app/ui/streamlit_app.py`:

- Dashboard System Check now calls the FastAPI system-check endpoint first.
- Brave usage/status reads through the FastAPI endpoint when backend is available.
- Find Leads now:
  - creates a run through FastAPI
  - creates a search plan through FastAPI
  - starts the existing runner through FastAPI
  - stores `current_run_id` and `find_show_results_run_id`
  - shows a Run Complete card after the backend run returns
  - loads current-run results through `GET /runs/{run_id}/results`
  - loads current-run summary through `GET /runs/{run_id}/summary`
  - loads export-ready count through `POST /exports/preview`
- Run monitor cards now read progress and summary through FastAPI first.
- Runs page Pause/Resume/Stop buttons now call FastAPI run-control endpoints.
- Review Leads now:
  - loads needs-review, approved, and rejected queues through FastAPI
  - sends approve/reject/save-for-later/do-not-export actions through FastAPI
  - still refreshes immediately with `st.rerun()` after actions
- Export page now:
  - gets export preview through FastAPI
  - generates Sales Action CSV/DOCX and Internal Debug CSV through FastAPI
  - keeps current-run-only as the default export scope
- Run Yield Report now reads through FastAPI when available.

### What Did Not Change

- No Brave API logic changed.
- No search query/provider logic changed.
- No validation/scoring/dedupe/cooldown logic changed.
- No database schema changed.
- No outreach automation added.
- No restricted-source/private-data behavior added.

### Tests Added / Updated

Updated `tests/test_streamlit_app_smoke.py`:

- Added a regression check that the operator flow imports and uses the FastAPI control-layer functions:
  - `api_create_run`
  - `api_create_run_plan`
  - `api_start_run`
  - `api_run_results`
  - `api_review_queue`
  - `api_review_action`
  - `api_export_preview`
  - `api_generate_export`
  - `api_run_yield_report`

### Test Results

Focused Streamlit/API tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_streamlit_app_smoke.py tests\test_backend_api.py -q --basetemp=.tmp\pytest-phase2-focused
```

Result:

```text
14 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest with project-local temp directory:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp=.tmp\pytest-phase2-all
```

Result:

```text
36 passed
```

### Browser/UI Verification

Restarted both local servers with:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop_all.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

Verified in the in-app browser at:

- `http://127.0.0.1:8501`

Checked:

- Dashboard loads without visible `Traceback`, `ImportError`, or backend API error.
- Backend status shows connected.
- Find Leads page loads.
- Country dropdown change from United Arab Emirates to United States updates City from Dubai to New York.
- Review Leads page renders through the backend queue endpoint.
- Export page renders export preview through the backend export-preview endpoint.
- Export page shows current selected run, records to export, skipped count, and export buttons.

Backend live endpoint checks:

- `GET http://127.0.0.1:8000/health` returned `{"status":"ok","mode":"local"}`.
- `GET http://127.0.0.1:8000/runs?limit=1` returned latest run metadata.
- `GET http://127.0.0.1:8000/brave/status` returned Brave usage and budget state.

### Known Notes

- Streamlit still has some local fallbacks if the backend API is offline, mainly to keep the local app from hard-crashing during development. The default path with both servers running uses FastAPI for the main operator workflow.
- Start Lead Run now uses the queue/runner API path rather than directly calling the old `GlobalLeadHunterAgent` from Streamlit.
- Backend `/runs/{run_id}/start` remains synchronous, so long runs can still keep the UI waiting. A future phase can move this to a background job/session model if needed.
- Pytest still reports a `.pytest_cache` write warning due Windows permissions, but tests pass with project-local `--basetemp`.
- Servers are currently running after restart:
  - Frontend: `http://127.0.0.1:8501`
  - Backend: `http://127.0.0.1:8000`

## 2026-05-15 - Phase 3 Run Completion Feedback

### Purpose

Implemented Phase 3 of the phased improvement plan: make completed runs easier to understand immediately, without opening Logs or Memory.

This phase only improves run feedback and operator visibility. It does not add new collection behavior, new providers, outreach automation, or changes to Brave/search/validation logic.

### UI Changes

Updated `app/ui/streamlit_app.py`:

- Added `render_run_completion_panel(...)`, a reusable plain-English run outcome panel.
- Added `notify_run_completion(...)`, a local Streamlit toast notification shown once per completed run in the current session.
- Dashboard now shows `Latest Run Outcome` for completed/stopped/failed latest runs.
- Find Leads now shows a full `Run Complete` / `Run Outcome` panel after a run finishes or when viewing a completed run.
- Runs page now shows `Selected Run Outcome` for completed/stopped/failed selected runs.

### Run Outcome Panel Shows

The new completion panel shows:

- Run ID and market
- outcome badge:
  - Target reached
  - Usable records found
  - Needs attention
  - Quality filters did their job
  - Review run quality
- Records Saved
- Ready / Review
- Rejected
- Brave Cost
- Candidates Found
- Existing Reused
- Duplicates Skipped
- Brave Requests
- Recommended next action from the yield report
- Plain-English saved-record location:
  - `Records saved locally under Run ID [id]. Open Review Leads to approve useful records, then Export using 'Export this run only'.`
- Optional expander:
  - `Why this run worked or failed`

### Safety / Output Notes

- The panel uses existing run summary, Brave usage, and lead yield report data.
- It does not expose raw errors, stack traces, score JSON, cooldown internals, or API keys.
- Sales-facing exports were not changed in this phase.
- No auto-email, auto-DM, form submission, WhatsApp automation, login use, private data collection, or restricted-source access was added.

### Tests Added / Updated

Updated `tests/test_streamlit_app_smoke.py`:

- Added checks that run completion feedback is present in the Streamlit operator UI:
  - `render_run_completion_panel`
  - `Latest Run Outcome`
  - `Run Outcome`
  - `Run Complete`
  - `Records Saved`
  - `Ready / Review`
  - `Rejected`
  - `Brave Requests`
  - `Brave Cost`
  - `Recommended next action`
  - saved Run ID wording
  - `Why this run worked or failed`
  - local toast notification hook

### Test Results

Focused Streamlit smoke tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_streamlit_app_smoke.py -q --basetemp=.tmp\pytest-phase3-ui
```

Result:

```text
9 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp=.tmp\pytest-phase3-all
```

Result:

```text
37 passed
```

### Browser/UI Verification

Restarted both local servers with:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop_all.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\start_all.ps1
```

Verified in the in-app browser:

- Frontend: `http://127.0.0.1:8501`
- Backend: `http://127.0.0.1:8000/health`

Checked:

- Dashboard loads.
- Backend shows connected.
- `Latest Run Outcome` appears.
- `Latest Run Summary` shows:
  - Run ID
  - outcome badge
  - Records Saved
  - Ready / Review
  - Rejected
  - Brave Cost
  - Recommended next action
  - saved-record location text
- No visible `Traceback`, `ImportError`, or `Backend API error`.

### Known Notes

- Completion notification uses Streamlit `st.toast` only; no external desktop notification dependency was added.
- The backend runner is still synchronous from the UI path. Long runs may keep the page waiting until the backend call returns.
- Pytest still reports a `.pytest_cache` write warning due Windows permissions, but tests pass with project-local `--basetemp`.
- Servers are currently running:
  - Frontend: `http://127.0.0.1:8501`
  - Backend: `http://127.0.0.1:8000`

## 2026-05-15 - Find Leads and Review Queue Flow Fix

### Purpose

The operator flow was confusing because a finished search did not clearly show the records from the current run on the Find Leads page, and approved records could still appear in the Needs Review queue until the UI was refreshed manually.

### UI Flow Changes

Updated `app/ui/streamlit_app.py`:

- Find Leads now stores the active run in `st.session_state["current_run_id"]` when a run starts or completes.
- Find Leads now shows a `Results from this run` section directly below the Start/Search controls.
- The results section explains that records are saved locally under the shown Run ID.
- Current-run result cards now show:
  - Total results from this run
  - New records
  - Existing records reused
  - Needs review
  - Ready to export
  - Rejected/skipped
- The current-run table uses plain-English sales fields only:
  - Company
  - Website
  - Location
  - Business Type
  - Contact Method
  - Contact Details
  - Why This Is A Good Lead
  - What To Check
  - Lead Usefulness
  - Status
- Added Find Leads filters:
  - All results from this run
  - Needs review
  - Ready to export
  - Rejected/skipped
  - Existing reused
- Added Find Leads shortcuts:
  - Go to Review These Leads
  - Export This Run
  - Start Another Search
- Review Leads now has a clear review scope selector:
  - Current run
  - Latest run
  - All runs
- Review Leads now separates:
  - Needs Review
  - Approved / Ready to Export
  - Rejected
- Needs Review now only includes active canonical leads whose current status is actually `needs_review`.
- Approved, rejected, archived, exported, duplicate child, and do-not-export records are excluded from the Needs Review queue.
- Approve, Reject, Save for Later, and Mark Do Not Export actions now update the database and immediately call `st.rerun()` so the queue refreshes.
- When no review records remain, Review Leads shows:
  - `No more new leads to review.`
- Export shortcuts set:
  - `export_scope = current_run_only`
  - selected/current run ID

### Frontend Verification

Verified live at `http://127.0.0.1:8501`:

- Dashboard loads.
- Find Leads loads.
- Country dropdown changes city options correctly:
  - United Arab Emirates shows Dubai.
  - Switching to India changes City to Mumbai and removes Dubai as the selected city.
- Find Leads shows `Results from this run` for the latest/current run.
- Current run metrics and result table render under the Start Lead Run button.
- Review Leads renders its review queue after the page rerun completes.
- Review Leads shows separate Needs Review, Approved / Ready to Export, and Rejected sections.
- Review Leads exposes an Export This Run shortcut.

### Test Results

Focused Streamlit smoke tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_streamlit_app_smoke.py -q
```

Result:

```text
5 passed
```

Main test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest
```

Result:

```text
29 passed
```

## 2026-05-15 - Find Leads Old-Run Visibility Cleanup

### Purpose

Find Leads was still confusing because the page could automatically fall back to the latest saved run and show old leads before the user started a new search. This made old database records look like they had just been found.

### UX Fix

Updated `app/ui/streamlit_app.py`:

- Find Leads no longer auto-loads `_latest_run_id()` results.
- Find Leads only shows `Results from this run` when:
  - a new run finishes in the current page flow, or
  - the user explicitly clicks `View latest saved run results`.
- Dashboard `Start New Lead Run` clears the Find Leads result view before navigating to Find Leads.
- `Start Another Search` clears the current result table and returns the page to the clean search setup state.
- Clean empty state now says:
  - `No active search on this page yet`
  - `Start a new lead run above. Saved records from older runs stay available in Review, Export, Runs, and Memory.`
- Added explicit buttons:
  - `View latest saved run results`
  - `Go to Review Leads`

### Frontend Verification

Verified live at `http://127.0.0.1:8501`:

- Find Leads opens cleanly without showing old leads.
- No old company rows are visible before starting or explicitly loading a saved run.
- `View latest saved run results` intentionally shows the latest saved run.
- `Start Another Search` clears those old results again.
- Country/city dependency still works:
  - UAE shows Dubai.
  - India switches City to Mumbai.
- Review Leads renders the review queue without leaking Find Leads controls.
- Review Leads shows Needs Review, Approved / Ready to Export, Rejected, and Export This Run.
- Review scope selector no longer creates Streamlit widget/session-state warnings.
- Frontend was restarted after the final patch and is listening on `http://127.0.0.1:8501`.
- Backend remains listening on `http://127.0.0.1:8000`.

### Test Results

Focused frontend smoke tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_streamlit_app_smoke.py -q
```

Result:

```text
6 passed
```

Main test and full pytest:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest
```

Result:

```text
test_system.py passed
30 passed
```

## 2026-05-15 - Find Leads Partial Results While Search Is Running

### Purpose

The Find Leads page could appear to run forever while records were already saved and visible from Export. The database showed recent runs with saved/exportable records while `research_runs.status` was still `running`, so the user did not see the saved data in the same workflow page.

### UX Fix

Updated `app/ui/streamlit_app.py`:

- Find Leads now detects the latest recent `running` run only when it already has saved records.
- It automatically shows those saved partial results on the Find Leads page.
- It does not auto-show old completed runs before a search.
- It ignores stale running runs once they are older than the configured runtime plus a grace window.
- Added clear message:
  - `This run is still in progress. Showing saved partial results as they arrive.`
- The same current-run result section is shown:
  - Total results
  - New records
  - Existing reused
  - Needs review
  - Ready to export
  - Rejected/skipped
  - current-run table
  - Review These Leads / Export This Run shortcuts

### Live Verification

Verified live at `http://127.0.0.1:8501`:

- Latest run `31` was still marked `running`.
- Run `31` already had saved records.
- Find Leads showed:
  - partial-results notice
  - `Results from this run`
  - `Run ID 31`
  - 3 total results
  - 2 needs review
  - 3 ready to export
  - Export This Run button
- The data is now visible on Find Leads instead of only being discoverable from Export.

### Test Results

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest
```

Result:

```text
test_system.py passed
31 passed
```

## 2026-05-15 - Live Brave Search Verification and Placeholder Name Cleanup

### Purpose

Verified that live discovery is actually using Brave Search API and checked whether the resulting sales action output is usable. The live smoke test confirmed Brave is working, but exposed one data-quality issue: a website with placeholder schema metadata was exported as `Example Corporation`.

### Brave Verification

Ran the controlled provider smoke test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe scripts\provider_smoke_test.py
```

Result:

```text
PROVIDER SMOKE TEST REPORT
run_id: 29
provider: Brave Search API
brave_enabled: yes
brave_key_configured: yes
masked_provider_key: brave_********iu8P
provider_requests_used: 5
estimated_cost: 0.025
provider_errors: []
raw_results_returned: 25
saved_records_reused: 0
new_records_created: 5
duplicate_records_merged: 5
rejected_records: 1
usable_records_produced: 5
STRONG PASS
```

The real API key was not printed. A scan confirmed the full key was not present outside `.env`.

### Quality Fix

Updated `app/services/lead_validation_service.py`:

- Added placeholder company-name rejection for values like:
  - `Example Corporation`
  - `Example Company`
  - `Demo Company`
  - `Test Company`
  - `Your Company`
- Added SEO-title rejection for page-title fragments like:
  - `Off-Plan Properties for Sale in Dubai`
  - `New Projects from Top Developers`
  - `Properties for Sale`
- Domain acronym fallback now preserves short domain brands as uppercase:
  - `opr.ae` -> `OPR`
  - `bnw.ae` style domains remain readable as acronyms
- Lowercase concatenated domain names now get readable brand spacing:
  - `sunrisedevelopers.com` -> `Sunrise Developers`

This prevents placeholder schema metadata from becoming a sales-facing company name. Existing records now display as `OPR` instead of `Example Corporation` in sales action output.

### Export Sanity Check

Checked and regenerated the live smoke export without spending additional Brave requests:

```text
exports\action_records_run_29_2026-05-15.csv
```

It contains 5 contactable records with contact values. After cleanup, the sales-facing company names are:

```text
Sunrise Developers | BNW Developments | MERED | H&H Development LLC | OPR
```

### Test Results

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest
```

Result:

```text
test_system.py passed
30 passed
```

## 2026-05-15 - Frontend Dependent Dropdown Fix and UI Smoke Test

### Problem

On the Find Leads page, changing `Country` did not immediately refresh the `City` options. The cause was Streamlit form batching: the country/city controls were inside a form, so Streamlit waited until submit before rerendering dependent widgets.

### Fix

Updated `app/ui/streamlit_app.py`:

- Removed the Find Leads market/limit widgets from the Streamlit form.
- Kept the `Start Lead Run` action as a normal primary button.
- Added stable widget keys:
  - `find_country`
  - `find_city`
  - `find_niche`
  - `find_target_type`
- Added `find_city_country` tracking so changing country resets city to the best default for that country.
- Country defaults:
  - United Arab Emirates -> Dubai
  - India -> Mumbai
  - United States -> New York
  - other countries -> first configured city
  - still keeps `Any city` as an explicit option.

### Browser UI Verification

Tested in the live Streamlit UI:

- UAE shows Dubai and UAE city choices.
- Switching country to India changes city to Mumbai.
- India city dropdown contains Pune and does not contain Dubai.
- Switching country to United States changes city to New York.
- United States city dropdown contains Miami and does not contain Mumbai.
- All main pages render without `Traceback`, `ImportError`, or API-key exposure:
  - Dashboard
  - Find Leads
  - Review Leads
  - Export
  - Runs
  - Memory
  - Settings
- Dashboard System Check renders successfully.
- Export page preview renders.
- Runs controls render as Pause Run / Resume Run / Stop Run.
- Review page renders with plain operator fields.

### Tests Added / Updated

Updated `tests/test_streamlit_app_smoke.py`:

- Added regression check that the Find Leads country/city controls are not inside the old form.
- Checks that dependent dropdown keys and country tracking are present.

### Test Results

Focused frontend smoke tests:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest tests\test_streamlit_app_smoke.py -q
```

Result:

```text
4 passed
```

Main integration script:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest with project-local temp directory:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest
```

Result:

```text
28 passed
```

## 2026-05-15 - Dashboard Alignment and Button Contrast Cleanup

### Purpose

The dark operator dashboard was usable, but the metric cards were not visually aligned because long export paths could stretch one card. Action buttons also needed stronger contrast so Start, Pause, Resume, and Stop controls are easier to see.

### UI Fixes

Updated `app/ui/streamlit_app.py`:

- Dashboard metric cards now use stable height, flex layout, and text clamping.
- The Last Export card now shows the export file name instead of a long full path.
- Metric subtitles now clamp to two lines and wrap safely.
- Metric values use ellipsis instead of expanding the card.
- Status badges no longer stretch across the whole card.
- Primary buttons now use a stronger teal/cyan gradient.
- Secondary buttons now use a dark high-contrast style with clear borders.
- Button text inherits the button color so labels stay visible.
- Run controls were renamed for clarity:
  - `Pause Run`
  - `Resume Run`
  - `Stop Run`

### Browser Verification

Verified in the local Streamlit UI:

- Dashboard cards are aligned.
- Long export paths no longer break card height.
- Start New Lead Run is visually stronger.
- Review/Export/View buttons are readable.
- Pause/Resume/Stop run controls are readable.
- No `Traceback` or `ImportError` appeared in the UI.

### Test Results

Main test:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe test_system.py
```

Result:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest with project-local temp directory:

```powershell
C:\Users\Pratik\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pytest -q --basetemp .tmp\pytest
```

Result:

```text
27 passed
```

## 2026-05-15 - Phase 5 Runtime Verification And Current Status

### Runtime Verification

- Restarted backend and frontend with `scripts\stop_all.ps1` and `scripts\start_all.ps1`.
- Backend health endpoint returned `{"status":"ok","mode":"local"}`.
- Streamlit frontend returned HTTP `200`.
- In-app browser smoke check loaded `http://127.0.0.1:8501/` with no `Traceback`, `ImportError`, or `ModuleNotFoundError`.

### Current Operator Flow

- Use `Find Leads` to start a run.
- Review run results on the same page or open `Review Leads`.
- In `Review Leads`, single approval still works as before.
- New Phase 5 batch approval is available for records labeled `Ready to contact`.
- Batch approval requires explicit confirmation and does not send outreach.
- Suggested messages remain drafts; the new `Copy Message` control only copies text.
- Use `Export` with `Export this run only` for fresh sales action files.

### Current Test Result

- `test_system.py`: passed.
- `pytest`: `38 passed`.

## 2026-05-15 - React Frontend Wiring, Live UI QA, And Export Safety Fix

### Purpose

The backend reliability/test phase did not require a new product screen, but the newer backend signals needed to be visible in the React operator dashboard. During live UI QA, one important export safety issue was found and fixed: `Export this run only` could ask the backend for records without a selected run, which risked showing old approved records.

### Frontend Wiring Added

Updated `frontend/src/main.jsx` and `frontend/src/styles.css`:

- Current-run result tables now include `Priority`, `Business Entity Type`, and `Target Match` columns.
- Reactivated leads are shown as `Reactivated Hot` in Find Leads and Review Leads.
- Review Leads now has a `Reactivated Hot only` filter.
- Review queue auto-refreshes every 6 seconds and has a manual `Refresh Queue` button.
- Export preview auto-refreshes every 8 seconds and has a manual `Refresh Preview` button.
- Selected/current run ID is persisted in browser local storage after a run starts, so refresh does not lose the run context.
- Run Yield Report now shows `Reactivated Hot` count and rejection breakdown rows.
- Memory now shows cooldown type alongside rejection reason and cooldown date.

### Backend/API Fixes

Updated `app/main.py`:

- API result rows now expose plain UI signals:
  - `Priority`
  - `Meta Ads`
- Review queue sorts `reactivated_hot` leads first.
- `POST /exports/preview` and `POST /exports/generate` now reject `current_run_only` requests when no `selected_run_id` is supplied.
- This prevents old/legacy/current-default data from leaking into a current-run export.

### Tests Added Or Updated

Updated:

- `tests/test_backend_api.py`
  - verifies result rows surface `Reactivated Hot`, `Active Meta Ads`, and Meta Ad status.
  - verifies `current_run_only` export preview fails without a selected run.
- `frontend/tests/e2e.mjs`
  - verifies no API key status/key leaks into React UI.
  - verifies no old lead appears before a run is selected.
  - verifies export without a current run shows zero records and a clear instruction.
  - verifies country changes reset city options.
  - verifies current run persists after reload.
  - verifies Reactivated Hot and Target Match display.
  - verifies approve/refresh/export workflow stays current-run-only.

### Test Results

Backend/API focused tests:

```text
19 passed
```

React frontend build:

```text
vite build passed
```

React E2E smoke:

```text
React dashboard E2E smoke passed.
```

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
179 passed
```

### Live UI QA Result

Live servers started:

- Backend: `http://127.0.0.1:8000`
- React frontend: `http://127.0.0.1:5173`

Live browser checks completed:

- Dashboard loaded from the live backend with no `Failed to fetch` error.
- No full API key was shown in the UI.
- Export with no selected run showed zero records and a clear `Start a run first` message.
- A tiny live Dubai/UAE run was started from the React UI with:
  - target leads: `1`
  - max Brave requests: `1`
  - max runtime: `1` minute
- Brave usage for live QA run 43:
  - requests used in run: `1`
  - estimated cost: `$0.005`
  - requests used today after QA: `49`
- Find Leads showed current-run saved records on the same page.
- Existing saved record reuse displayed useful lead data instead of cooldown-only output.
- Export for selected run 43 showed one current-run exportable record.
- Serious browser console errors: none.
- QA run 43 was stopped after verification to avoid unnecessary processing.

### API Key Status

- Brave Search API key is configured and working.
- No additional key is needed for Brave-backed searches.
- Google CSE is not configured. If Google CSE fallback/secondary search is used later, it will need:
  - `GOOGLE_CSE_API_KEY`
  - `GOOGLE_CSE_ID`
- Default tests do not make live provider calls.

### Known Notes

- The local `.venv` remains broken in this desktop environment, so verification here used the bundled Codex Python runtime with the project `.venv\Lib\site-packages` on `PYTHONPATH`. The `scripts\recreate_venv.ps1` repair flow remains the correct fix on the user's Windows machine.
- The QA run intentionally used only one Brave request. Larger live quality checks should be run deliberately because they consume the monthly Brave budget.

## 2026-05-15 - Public Source Controls, Portal Directories, and Meta Live Smoke

### What Changed

- Added run-level source controls so each research run records whether it should use:
  - Brave Search API discovery.
  - Public portal directory seeds.
  - Meta Ad Library active-ad checks for strong Tier 1/Tier 2 candidates.
- Wired those source controls through:
  - FastAPI run creation.
  - Research run database fields.
  - Autonomous runner source routing.
  - Account intelligence Meta-check enable/disable behavior.
  - React Find Leads source checkboxes.
- Improved direct public portal extraction:
  - PropertyFinder UAE developer directory now extracts developer profile names from `/new-projects/dev-lp/` links.
  - MagicBricks Mumbai builder directory now extracts builder names from `-buid-` builder profile links.
  - Blocked/error pages and portal navigation labels are filtered out before they become seed records.
- Added `scripts/live_source_smoke.py` to verify live public source availability without outreach, login, cookies, captcha bypass, or private data access.

### Files Affected

- `app/core/database.py`
- `app/main.py`
- `app/services/autonomous_research_runner.py`
- `app/agents/account_intelligence_agent.py`
- `app/agents/portal_seed_agent.py`
- `frontend/src/main.jsx`
- `frontend/src/styles.css`
- `frontend/tests/e2e.mjs`
- `tests/test_backend_api.py`
- `tests/test_portal_seed_agent.py`
- `scripts/live_source_smoke.py`
- `scripts/start_react_frontend.ps1`

### Source Behavior

- Brave remains the main metered live search provider and still respects daily, monthly, per-run, and per-task budget limits.
- Portal directory records are discovery seeds only. They do not become exportable leads directly; they still must pass official website verification, contact validation, quality gates, dedupe, and export filtering.
- Meta Ad Library checks are best-effort active-ad checks only. The system stores active-ad boolean/count estimate/check URL evidence and does not extract ad creative, targeting, personal data, or private data.

### Live Source Smoke Results

Command run with live public network access:

```text
scripts/live_source_smoke.py
```

Observed live results:

- PropertyFinder UAE/Dubai public developer directory returned real developer names:
  - Emaar Properties
  - Binghatti Developers
  - Sobha Realty
  - Aldar Properties PJSC
- MagicBricks Mumbai public builder directory returned real builder names:
  - Lodha Developers Limited
  - Godrej Properties
  - Kalpataru Ltd
  - Hiranandani Group
  - Runwal Group
- Bayut developer page returned no usable records in the live check.
- 99acres builder page returned an access-denied/error page in the live check, so it was skipped safely.
- Meta Ad Library active-status URL for Emaar Properties / AE loaded safely, but no active ad cards were detected in this run:
  - `active_ads_found=False`
  - `ad_count_estimate=unknown`

### Test Results

Focused backend/API/frontend tests:

```text
32 passed
```

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
181 passed
```

React dashboard E2E smoke:

```text
React dashboard E2E smoke passed.
```

### Live UI QA Result

Live servers:

- Backend: `http://127.0.0.1:8000`
- React frontend: `http://127.0.0.1:5173`

Live UI checks completed:

- Find Leads displays source checkboxes for Brave Search, Portal directories, and Meta Ad Library.
- Source summary updates before the run starts.
- A tiny live UAE/Dubai run was started from React with target leads `1`, max Brave requests `1`, and max runtime `1` minute.
- Brave usage for run 44:
  - requests used in run: `1`
  - estimated cost in run: `$0.005`
- Find Leads showed current-run live data on the same page.
- Review Leads showed the current run queue after refresh.
- Export defaulted to `Export this run only` and previewed current-run exportable records only.
- QA run 44 was stopped after verification to avoid unnecessary budget/processing use.
- React start script now normalizes duplicate Windows `PATH`/`Path` environment keys before `Start-Process`, preventing the frontend restart failure seen during QA.
- Fresh backend and React frontend servers were restarted after changes.

### API Keys Needed

- Current live Brave search works with the existing Brave key.
- No API key is needed for public portal directory checks.
- No API key is needed for the public Meta Ad Library check.
- Google CSE remains optional and is not required for the current flow. If enabled later, it needs `GOOGLE_CSE_API_KEY` and `GOOGLE_CSE_ID`.

## 2026-05-15 - Sales Row Company Name and Contact Warning Cleanup

### What Changed

- Improved final sales-facing company-name cleanup for SEO/title phrases.
  - Titles like `Top New York Real Estate Agents` are now treated as generic SEO phrases.
  - Domain fallback can split brand-like domains such as `nobleblackandpartners.com`.
  - `nobleblackandpartners.com` now displays as `Noble Black & Partners`.
- Sales Action `What To Check Before Contacting` now only includes warnings relevant to the selected final contact method.
  - Phone rows no longer show email-domain or Media/PR inbox warnings when phone is the selected contact method.
  - Email rows still show email-domain warnings when email is the selected contact method.
- Updated the legacy system assertion that previously expected Media/PR warnings on a phone-selected Sales Action row.

### Files Affected

- `app/services/lead_validation_service.py`
- `app/services/export_service.py`
- `tests/test_result_quality.py`
- `test_system.py`

### Test Results

Focused result-quality tests:

```text
7 passed
```

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
183 passed
```

### Notes

- Verification in this Codex desktop session used bundled Python with the project `.venv\Lib\site-packages` on `PYTHONPATH` because the local `.venv\Scripts\python.exe` still points to a missing base Python. The project includes `scripts\recreate_venv.ps1` for repairing that on the Windows machine.

## 2026-05-16 - V2 Phase 2 Personal Outreach Tracker

### What Changed

- Added CRM-lite outreach tracking fields on leads:
  - `contact_status`
  - `first_contacted_at`
  - `last_contacted_at`
  - `last_reply_at`
  - `next_follow_up_at`
  - `contact_channel_used`
  - `outreach_notes`
  - `outreach_count`
- Added `OutreachTrackerService` for manual operator tracking only:
  - log contact
  - log reply
  - set follow-up date
  - update outreach status
  - pipeline summary
  - due follow-ups
  - stale no-reply list
  - recently contacted list
- Added FastAPI outreach endpoints:
  - `POST /leads/{lead_id}/outreach/log-contact`
  - `POST /leads/{lead_id}/outreach/log-reply`
  - `POST /leads/{lead_id}/outreach/set-follow-up`
  - `POST /leads/{lead_id}/outreach/update-status`
  - `GET /outreach/pipeline`
  - `GET /outreach/due-follow-ups`
  - `GET /outreach/stale-no-reply`
- Added a React `Pipeline` page between Review Leads and Export:
  - status count cards
  - due-this-week table
  - quick actions for manual contact/reply/follow-up/status updates
  - stale no-reply list
  - recently contacted list
- Added outreach status visibility to sales-facing rows through `Contact Status`.
- Added Sales Action export columns:
  - `Contact Status`
  - `Last Contacted`
  - `Next Follow Up`
  - `Outreach Notes`
- Added Export toggle:
  - `Only export Not Contacted leads`
  - default on in React
  - backend receives explicit `only_not_contacted`
- Export preview now reports `already_contacted_records_skipped`.

### Files Affected

- `app/core/database.py`
- `app/models/lead.py`
- `app/services/outreach_tracker_service.py`
- `app/services/export_service.py`
- `app/services/run_visibility_service.py`
- `app/agents/export_agent.py`
- `app/main.py`
- `frontend/src/api.js`
- `frontend/src/main.jsx`
- `frontend/src/styles.css`
- `frontend/tests/e2e.mjs`
- `tests/test_outreach_tracker_service.py`
- `tests/test_backend_api.py`
- `tests/test_export_flow.py`
- `tests/test_phase17_react_frontend.py`

### Tests Added

- Outreach service tests:
  - contact logging updates status/timestamps/counts
  - reply logging updates reply status/timestamp
  - due follow-ups filter by date window
  - stale no-reply excludes replied leads
  - pipeline summary counts statuses
  - not-contacted export filter blocks already-contacted records
- API endpoint test for outreach contact, reply, follow-up, and pipeline reads.
- Export test for new Sales Action outreach columns and not-contacted filter.
- React E2E flow now covers the Pipeline page and the default not-contacted export toggle.

### Test Results

Focused tests:

```text
32 passed
```

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
202 collected / 202 passed
```

React dashboard E2E smoke:

```text
React dashboard E2E smoke passed.
```

### Live UI QA Result

- The in-app browser blocked localhost with `ERR_BLOCKED_BY_CLIENT`, so live QA used Playwright against the real local FastAPI backend and React preview.
- Backend health passed on `http://127.0.0.1:8000`.
- React preview loaded on `http://127.0.0.1:5173`.
- A local QA run/lead was inserted into the real SQLite database for UI verification without spending Brave/API credits:
  - run ID `50`
  - lead ID `159`
- Browser QA verified:
  - Dashboard loads.
  - Pipeline page loads.
  - QA lead appears in Pipeline.
  - `Log Contact` updates the local database and shows success.
  - Export page shows `Only export Not Contacted leads`.
  - Export preview shows `Already Contacted Skipped`.
  - No API key/masked-key text appears in the React UI.
  - No internal technical field names appeared in the checked user-facing pages.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Discovery Yield Per Run Improvements

### What Changed

- Improved early search task selection so small Brave budgets are spent first on fresher, higher-intent discovery queries instead of mostly known-brand seed queries.
  - Added active-intent query templates for `register interest`, `request callback`, `book a viewing`, `new launch`, `payment plan`, `contact form`, and WhatsApp/inquiry paths.
  - Kept market seed-brand queries in the queue for compatibility and fallback, but moved them behind fresher discovery intent so duplicate-heavy known domains are less likely to consume the first few paid requests.
- Updated query priority scoring so active buyer/inquiry journey signals receive a stronger queue boost.
- Updated autonomous runner query memory:
  - The runner still records the search when the provider returns results.
  - After candidate processing, it now rewrites the same query memory row with real final outcome counts: useful leads, duplicates, rejected records, timeouts, and task quality score.
  - This gives future queue selection better data about duplicate-heavy or weak queries.
- Added bounded smart expansion:
  - If a task produces useful signals but too few fresh strong leads, the runner adds a few high-intent follow-up tasks for the same market/target.
  - Expansion respects the existing run search-query cap, task cap, search budget, and target remaining count.
  - Weak duplicate-only tasks do not expand.
  - Expansion tasks are query-only candidates and still go through the existing Brave budget, official website verification, contact discovery, quality gates, dedupe, and export rules.

### Files Affected

- `app/agents/country_research_planner.py`
- `app/services/autonomous_research_runner.py`
- `tests/test_task_queue.py`
- `tests/test_execution_flow.py`

### Tests Added

- Planner keeps seed-brand queries available but prioritizes fresh discovery intent before seed-brand queries.
- Query memory can store duplicate-heavy outcomes and skip weak repeated queries.
- Runner persists final task outcome counts back into query memory after processing.
- Runner adds smart expansion tasks after useful-but-insufficient results.
- Runner does not expand after weak duplicate-only results.

### Tests Run

```text
.\.venv\Scripts\python.exe -m pytest tests\test_task_queue.py tests\test_execution_flow.py -q
Result: 16 passed

.\.venv\Scripts\python.exe test_system.py
Result: passed

.\.venv\Scripts\python.exe -m pytest -q
Result: passed

npm.cmd run test:e2e
Result: React dashboard E2E smoke passed
```

### Known Limitations

- This phase improves yield selection and follow-up task generation but does not increase configured Brave budgets.
- Expansion only helps when useful signals are found before the run hits hard page/runtime limits. If a run stops very early on max pages, the next tuning target is page/item budget allocation per task.
- No live provider run was executed in this phase; provider behavior remains controlled by the existing live smoke/acceptance scripts and UI run flow.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`
- In-app browser smoke check passed on Dashboard and Find Leads.
- Browser console error count during smoke check: `0`.

## 2026-05-16 - Association Filter, Live Wiring Verification, And Pain-Signal Readiness

### Why

Three live-output quality issues needed hardening:

- Real estate boards, MLS bodies, and realtor associations should not enter the lead pipeline as sales targets.
- Email verification and decision-maker extraction had columns and services, but the live runner path needed a regression proving they are called and persisted.
- A lead should not be marked `Ready to contact` only because it is a brokerage with a phone number. Automation outreach needs a real pain signal or trigger.

### What Changed

- Extended the institutional rejection helper in `app/services/lead_validation_service.py`.
  - CREB, realtor boards, MLS bodies, real estate boards, and association language now reject at verification as `industry_association`.
  - Known domains such as `creb.com`, `nar.realtor`, `realtor.ca`, `trreb.ca`, and similar board/association signals are blocked before scoring/export.
- Fixed live-run email verification persistence in `app/core/database.py`.
  - `email_verification_status`, checked timestamp, notes, MX host, and SMTP code are now included in the extra lead-column update path.
  - Default values such as `not_checked` can now be replaced by real statuses like `deliverable`, `no_mx`, `risky_catchall`, or `unknown_smtp_refused`.
  - This was the reason email verification could appear wired but still save as `not_checked` on newly inserted leads.
- Verified decision-maker extraction is wired into the autonomous runner path.
  - Added a regression proving passed Level 4+ leads call decision-maker research and persist the primary decision-maker fields.
- Tightened Sales Action readiness in `app/services/export_service.py`.
  - `Ready to contact` now requires a real automation pain signal from `lead_capture_gap`, audit summary, trigger, pitch angle, or related public journey signal.
  - Broker/company plus phone alone is now `Review before contact`.
  - The Sales Action `Why This Is A Good Lead` text now carries the automation opportunity when a signal exists.
- Tightened final export quality in `app/agents/export_agent.py`.
  - Main export quality now requires a clear automation pain signal, not just a contact path.

### Tests Added

- `tests/test_result_quality.py`
  - CREB/real estate board rejects as `industry_association`.
  - Phone-only brokerage without an automation pain signal is not `Ready to contact`.
  - Sales Action row carries the automation pain signal when present.
  - Final export quality blocks leads with no automation pain signal.
- `tests/test_execution_flow.py`
  - Autonomous runner persists email verification fields and evidence.
  - Autonomous runner calls decision-maker research for a passed Level 4+ lead and persists primary decision-maker fields.

### Test Results

- `.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_execution_flow.py tests\test_email_verification_service.py tests\test_decision_maker_extractor.py -q` passed.
- `.\.venv\Scripts\python.exe test_system.py` passed.
- `.\.venv\Scripts\python.exe -m pytest -q` passed (`237` tests).
- `npm.cmd run test:e2e` passed.
- Live React sanity check at `http://127.0.0.1:5173` passed with Dashboard/Find Leads visible and browser console error count `0`.

### Known Notes

- This phase did not add providers or change Brave behavior.
- Decision-maker extraction can still produce no named contact when public pages do not expose a high-confidence executive name. The runner path is now verified; lack of output should mean no compliant public signal was found, not that the runner skipped the step.
- Email SMTP checks may still return `unknown_smtp_refused`, `timeout`, or `mx_ok` depending on the local network and remote mail server behavior. The saved status now reflects the actual check result.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - Institutional Domain And Evidence-Backed Label Fix

### Why

Live output showed a municipal government page (`www.calgary.ca`) reaching the Sales Action output as a real estate developer. The row also exposed a raw markdown-style URL as the company name and assigned a business type without enough page evidence.

### What Changed

- Added an institutional-domain rejection helper in `app/services/lead_validation_service.py`.
  - Blocks `.gov`, `.edu`, common public-institution domains, known municipal `.ca` domains, council/chamber/authority/ministry/department/university patterns, and government/municipal title/page text.
  - This runs at verification time, before a candidate can become a qualified lead.
- Hardened company-name cleanup in `app/services/lead_validation_service.py`.
  - Strips markdown links and URL-shaped names.
  - Treats bare domains, `www.` values, and markdown URL labels as generic/unusable identity text.
  - Falls back to domain-derived brand text when possible instead of showing raw markdown.
- Tightened business entity classification in `app/services/lead_validation_service.py`.
  - `Real estate developer` now requires actual page/company evidence, not only target context plus weak planning/property words.
  - Unknown/no-evidence rows remain `Unknown / needs review`, which cannot become `Exact fit`.
- Wired institutional rejection into `app/agents/official_website_verification_agent.py`.
  - Candidates are rejected before fetch when the domain/title/snippet already proves institutional status.
  - Fetched page title/body can also reject the candidate if institutional evidence appears after fetch.
- Added an export safety net in `app/agents/export_agent.py` and `app/services/export_service.py`.
  - Already-saved institutional rows are blocked from Sales Action export.
  - Direct Sales Action row building skips institutional rows when generating contact-ready output.
- Preserved practical lead usefulness behavior in `app/services/export_service.py`.
  - Records with no usable contact path remain `Save for later`, rather than becoming reviewable only because business type needs evidence.

### Tests Added

- `tests/test_result_quality.py`
  - Calgary-style municipal domain is rejected at official website verification.
  - Markdown/URL-shaped company name does not survive as the final company identity.
  - Business entity type requires developer evidence.
  - Existing saved institutional records are blocked by the export safety net.

### Test Results

- `.\.venv\Scripts\python.exe -m pytest tests\test_result_quality.py tests\test_user_facing_output.py -q` passed.
- `.\.venv\Scripts\python.exe test_system.py` passed.
- `.\.venv\Scripts\python.exe -m pytest -q` passed.
- `npm.cmd run test:e2e` passed.
- Live React sanity check at `http://127.0.0.1:5173` passed with Dashboard/Find Leads visible and browser console error count `0`.

### Known Notes

- This is a quality-gate fix only. No new discovery sources, outreach automation, or provider behavior were added.
- The institutional filter is intentionally conservative for public-sector/education/chamber/council domains so they do not consume sales review or export slots.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`

## 2026-05-16 - React Dashboard Density And Color Cleanup

### Why

The React dashboard was technically functional but visually tight. Cards, tables, and the page header felt cramped, and the empty Recent Activity area looked like another dense table even when there was no active-run work to show.

### What Changed

- Increased the main content width, page padding, dashboard grid gap, and card/KPI spacing.
- Gave the page header a darker raised surface with clearer border separation.
- Strengthened primary and danger button visibility without changing behavior.
- Made KPI cards taller and easier to scan with stronger tone borders.
- Softened table surfaces and row hover states so dense tables are easier to read.
- Changed Dashboard Recent Activity to show a plain empty state when there is no active-run review activity.
- Kept contact history scoped to the Pipeline page so Dashboard activity does not imply actions the operator did not take.

### Files Affected

- `frontend/src/styles.css`
- `frontend/src/pages/Dashboard.jsx`
- `tests/test_phase17_react_frontend.py`

### Tests And QA

Focused React/UI regression:

```text
19 passed
```

React production build:

```text
vite build passed.
```

React E2E smoke:

```text
React dashboard E2E smoke passed.
```

Live frontend QA against `http://127.0.0.1:5173`:

- Dashboard loaded successfully.
- New dashboard layout classes were active.
- KPI card minimum height: `154px`.
- Dashboard grid gap: `24px`.
- Header padding: `24px`.
- Browser console errors: `0`.
- No `Failed to fetch` message was visible.

### Current Server State

- Backend remains available at `http://127.0.0.1:8000`
- React frontend restarted at `http://127.0.0.1:5173`

## 2026-05-16 - Live Output Acceptance QA After Email Verification

### Scope

Ran a controlled live output acceptance test for the current React + FastAPI + Brave + Email Status flow.

Configuration:

- Country/city: `United Arab Emirates / Dubai`
- Niche: `real estate`
- Target type: `developer / premium brokerage`
- Target usable leads: `10`
- Max Brave/search tasks: `25`
- Max runtime: `15 minutes`
- Export scope: `current_run_only`
- Outreach automation: none

### Live Run Result

- Run ID: `59`
- Run status: `completed`
- Brave requests used: `2`
- Estimated Brave cost: `$0.01`
- Raw results returned: `20`
- Candidates/items reviewed: `11`
- New records created: `17`
- Existing records reused: `1`
- Duplicates skipped: `12`
- Rejected records: `3`
- Sales Action rows exported: `7`
- Ready to contact: `3`
- Review before contact: `4`
- Bad email rows in Sales Action export: `4`
- Unknown/not-checked email rows in Sales Action export: `3`
- Deliverable/mx_ok email rows in Sales Action export: `0`
- Wrong-market rows: `0`
- Unrelated email-domain rows marked Ready to contact: `0`
- Rows with no contact value: `0`
- API key text found in UI/export/logs: `No`

Generated files:

```text
exports/sales_action_export_run_59_live_output_qa_cleaned.csv
exports/internal_research_export_run_59_live_output_qa_cleaned.csv
exports/run_yield_report_run_59_20260516_141657.csv
exports/run_yield_report_run_59_20260516_141657.md
```

### Acceptance Status

Final status: `PASS`

It did not reach `STRONG PASS` because the run exported `7` Sales Action rows, below the `10` row strong-pass threshold. The quality gates passed:

- At least one Sales Action row exported.
- No wrong-market rows.
- No unrelated email-domain row was marked Ready to contact.
- No row was missing a contact value.
- No technical/debug text remained in the cleaned Sales Action export.
- No API key text appeared in UI/export/log checks.

### Bug Found And Fixed

The first QA pass failed because `contains_technical_failure_text()` treated safe social URLs with underscores, such as Instagram handles, as internal snake_case debug text. This caused a false positive even though the Sales Action row itself was human-readable.

Fix:

- `contains_technical_failure_text()` now strips URLs, emails, and social handles before checking snake_case/internal labels.
- Real internal text such as `validation_status` is still detected.

Files changed:

- `app/services/export_service.py`
- `tests/test_user_facing_output.py`

### Test Results

Focused export/user-facing regression:

```text
20 passed
```

Required suite after the fix:

```text
test_system.py passed
pytest: 228 passed
React E2E: React dashboard E2E smoke passed
```

Live frontend check after restart:

```text
Dashboard loaded: yes
Failed to fetch visible: no
Browser console errors: 0
```

### Current Server State

- Backend restarted and healthy at `http://127.0.0.1:8000`
- React frontend restarted and healthy at `http://127.0.0.1:5173`

## 2026-05-16 - Dashboard Heatmap Zero-State Cleanup

### Why

When all tier counts were zero, the dashboard heatmap still rendered three colored segments labeled `Tier 1 0`, `Review 0`, and `Rejected 0`. The segments were cramped and looked like a broken chart.

### What Changed

- The heatmap now shows a calm empty state when there is no tier distribution yet.
- Zero-count segments are no longer rendered.
- When tier data exists, only segments with actual counts appear.
- Segment minimum width was increased for readability when real counts are present.

### Files Affected

- `frontend/src/pages/Dashboard.jsx`
- `frontend/src/styles.css`
- `tests/test_phase17_react_frontend.py`

### Tests And QA

Focused React/UI regression:

```text
20 passed
```

React production build:

```text
vite build passed.
```

Live frontend QA against `http://127.0.0.1:5173`:

- Dashboard loaded successfully.
- Heatmap showed: `No tier distribution yet. Start or complete a run to populate this.`
- No cramped zero-count heatmap labels were rendered.
- Browser console errors: `0`.
- No `Failed to fetch` message was visible.

### Current Server State

- Backend remains available at `http://127.0.0.1:8000`
- React frontend restarted at `http://127.0.0.1:5173`

## 2026-05-16 - Live Frontend QA + Bounded Source Test

### What Changed

- Ran a fresh React frontend QA pass against the live FastAPI backend.
- Started a bounded live search from the React Find Leads page with:
  - Brave Search enabled
  - Portal directories enabled
  - Meta Ad Check enabled
  - target leads `3`
  - max Brave requests `5`
  - max runtime minutes `6`
- Fixed one live source-quality issue:
  - Meta Ad checks could receive placeholder/generic company names such as `Example Corporation` when the lead had a usable official website.
  - The Meta check path now cleans the company name with the same domain fallback logic used by sales output.
  - Example: `Example Corporation` on `https://opr.ae` now becomes `OPR` before a Meta check is attempted.
  - Truly generic names without a useful website fallback are skipped instead of wasting a Meta check.

### Files Affected

- `app/agents/account_intelligence_agent.py`
- `tests/test_meta_ad_check_agent.py`
- `WORKLOG.md`

### Tests Run

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
223 passed
```

React E2E:

```text
React dashboard E2E smoke passed.
```

Focused tests:

```text
24 passed
```

### Live UI QA Result

- Backend health passed: `http://127.0.0.1:8000/health`.
- React frontend served successfully: `http://127.0.0.1:5173`.
- Browser workflow checked:
  - Dashboard
  - Find Leads
  - Review Leads
  - Pipeline
  - Export
  - Runs
  - Memory
  - Settings
  - Health Report
- No `Failed to fetch` state was observed.
- No `Could not load data` state was observed.
- Browser console errors: `0`.
- Stop control was tested from the Find Leads page and correctly changed run status to `stopped_by_user`.

### Live Search Result

- Run ID: `56`
- Market: `United Arab Emirates / Dubai`
- Niche: `real estate`
- Target type: `developer / premium brokerage`
- Final status: `stopped_by_user`
- Runtime observed: about `8.77 minutes`
- Reason stopped: manual stop from UI after proving saved partial results
- Tasks created: `15`
- Tasks completed: `0`
- Items reviewed: `8`
- Run item statuses:
  - completed: `8`
  - existing record reused: `1`
  - skipped low quality: `1`
- Candidates found: `14`
- New records saved: `6`
- Existing records reused: `1`
- Duplicate records skipped: `1`
- Needs review records: `3`
- Approved records: `3`
- Export-ready records: `6`
- Reactivated hot records: `1`

### Source Behavior Observed

Brave Search:

- Working.
- Run ID `56` recorded one Brave API request.
- Query used: `Dubai off plan property developer official website`.
- HTTP status: `200`.
- Estimated run cost: `$0.005`.
- Daily Brave usage after run: `5` requests, estimated `$0.025`.
- Monthly Brave usage after run: `138` requests, estimated `$0.69`.

Portal directories:

- Enabled in the UI and saved on the run.
- `portal_seed_count = 0` for this run.
- No portal-origin records were produced in this specific bounded run.

Meta Ad Library:

- Enabled in the UI and saved on the run.
- Existing/cached Meta evidence showed `No active ads detected`.
- Recent live Meta checks still fail safely where Facebook Ad Library is blocked by robots policy.
- No bypass was attempted.
- Fix added so future Meta checks use real/domain-fallback company names instead of placeholders.

### Sales Action Export Check

Generated export:

```text
exports/sales_action_export_run_56_UnitedArabEmirates_Dubai_2026-05-16.csv
```

Export QA:

- Rows exported: `6`
- Ready to contact: `3`
- Review before contact: `3`
- Do not contact rows: `0`
- Wrong-market rows: `0`
- Technical/debug text found: `false`
- Companies exported:
  - Dubai Offplan Properties
  - GRD Off Plan Dubai
  - Offplan Dubai
  - OffPlans
  - Uae Offplan
  - OPR

### QA Findings

- The app produced live usable records through Brave-backed discovery and memory reuse.
- Export output stayed sales-facing and did not leak technical fields.
- Current portal-directory path did not produce records in this bounded run.
- Meta Ad Library is currently best-effort only because direct checks are blocked by robots policy in live use.
- The run exceeded the requested 6-minute UI runtime before manual stop. This was fixed after the QA pass by adding a runtime-limit guard inside task processing so the runner will not start another search/candidate batch after max runtime has already been reached.

### Follow-Up Fix: Runtime Limit Enforcement

- Updated `app/services/autonomous_research_runner.py` so `_process_task()` receives the run start time.
- Before starting a search and before each candidate result, the runner now checks the configured max runtime.
- If the runtime has already been reached before a new search starts:
  - no provider request is made
  - task remains pending for safe resume
  - progress summary records a runtime-limit note
- If runtime is reached while iterating candidate results:
  - the task saves partial progress and stops processing more candidates
  - the outer runner stops on the normal max-runtime rule
- Added regression coverage in `tests/test_execution_flow.py`.

Post-fix tests:

```text
Focused execution/source tests: 14 passed
test_system.py passed
Full pytest: 224 passed
React E2E: React dashboard E2E smoke passed
```

Post-fix server state:

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`
- Browser post-restart smoke check passed with no `Failed to fetch`, no `Could not load data`, and no console errors.

## 2026-05-16 - Dashboard Recent Activity Scope Fix

### What Changed

- Fixed Dashboard Recent Activity so it no longer mixes global Pipeline `recently_contacted` rows into the active-run activity feed.
- The Dashboard now shows active-run review activity only.
- Manual contact history remains available in the Pipeline page, where it belongs.
- Updated the Dashboard helper text to:
  - `Latest review work from the active run. Manual contact history lives in Pipeline.`

### Why

The live database contained one contacted lead created during earlier UI QA:

```text
lead_id 23 - Live UI QA contact log
```

The Dashboard was reading global Pipeline `recently_contacted` rows, so it could show `Recently contacted` even when the operator had not done anything in the current session or current run. That was misleading.

### Files Affected

- `frontend/src/pages/Dashboard.jsx`
- `tests/test_phase17_react_frontend.py`
- `WORKLOG.md`

### Tests

```text
tests/test_phase17_react_frontend.py tests/test_phase4_react_ui_polish.py: 18 passed
React dashboard E2E smoke passed
```

### Live UI QA

- React frontend rebuilt and restarted on `http://127.0.0.1:5173`.
- Dashboard reload verified:
  - Recent Activity section still renders.
  - `Recently contacted` is no longer shown on Dashboard.
  - The QA contact lead is no longer shown on Dashboard.
  - Helper text points contact history to Pipeline.
  - No `Failed to fetch` state.
- Logs:
  - `.run/backend.log`
  - `.run/backend.err.log`
  - `.run/react_frontend.log`
  - `.run/react_frontend.err.log`

### Limitations

- Phase 2 does not send outreach. It only tracks manual actions.
- Live QA intentionally did not run Brave discovery to avoid unnecessary API spend because this phase changed pipeline tracking, not discovery quality.
- The QA lead remains in the local database as a clearly named test record: `Phase 2 Pipeline QA Estates`.

## 2026-05-16 - Improvement Plan V2 Phase 3: Decision-Maker Discovery From Press/News Pages

### What Changed

- Added a public press/news decision-maker extractor that reads already-loaded official website HTML and identifies named executives from press/news attribution patterns.
- Extended decision-maker research to include same-domain public press/news paths such as `/press`, `/news`, `/media-room`, `/newsroom`, `/announcements`, and `/insights`.
- Saved high-confidence public decision makers into new primary decision-maker lead fields while keeping medium/low-confidence candidates in `additional_decision_makers_json` for operator review.
- Added audit evidence rows with `evidence_type = decision_maker_press_news` so the source snippet and observed pages are retained.
- Wired autonomous research to run decision-maker research for quality-passed Level 4+ candidates without changing discovery, Brave, or outreach behavior.
- Added a React Review UI decision-maker section with primary display, other candidates, source link, and `Approve as primary`.
- Added a FastAPI endpoint to approve a public decision-maker candidate as the primary decision maker.
- Added Sales Action export columns:
  - `Decision Maker Name`
  - `Decision Maker Title`
  - `Decision Maker Source`
- Suggested first messages now address a high-confidence public decision maker by name when available; otherwise they fall back to the existing generic opener.

### Purpose

This improves personalization quality for high-ticket real estate outreach without adding private data collection, profile scraping, login use, or outreach automation. The operator can now see named public executives from official press/news pages and manually approve candidates when needed.

### Files Affected

- `app/services/decision_maker_extractor.py`
- `app/services/decision_maker_service.py`
- `app/agents/contact_discovery_agent.py`
- `app/services/autonomous_research_runner.py`
- `app/core/database.py`
- `app/models/decision_maker.py`
- `app/models/lead.py`
- `app/services/export_service.py`
- `app/main.py`
- `frontend/src/api.js`
- `frontend/src/main.jsx`
- `frontend/src/styles.css`
- `tests/test_decision_maker_extractor.py`
- `tests/test_decision_maker_research.py`
- `tests/test_export_flow.py`
- `tests/test_phase17_react_frontend.py`

### Tests Added

- Press/news extractor tests:
  - chairman quote attribution extracts a high-confidence executive
  - CEO, Managing Director, and Marketing Director patterns are recognized
  - repeated mentions upgrade confidence
  - personal LinkedIn anchor text is ignored
- Decision-maker persistence tests:
  - high-confidence candidate saves to primary fields
  - low/medium candidate is stored for review but not auto-primary
  - evidence row is created
  - approve-primary API updates the primary decision-maker fields
- Export tests:
  - Sales Action export includes decision-maker columns
  - high-confidence decision maker appears in the export
  - suggested first message starts with the decision-maker name
- React contract test now includes the approve-primary endpoint.

### Test Results

Focused Phase 3 tests:

```text
27 passed
```

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
208 collected / 208 passed
```

React dashboard E2E smoke:

```text
React dashboard E2E smoke passed.
```

### Live UI QA Result

- The in-app browser still blocks localhost with `ERR_BLOCKED_BY_CLIENT`, so live QA used Playwright against the real local FastAPI backend and React preview.
- Backend health passed on `http://127.0.0.1:8000`.
- React preview loaded on `http://127.0.0.1:5173`.
- A local QA run/lead was inserted into the real SQLite database for UI verification without spending Brave/API credits:
  - run ID `51`
  - lead ID `160`
- Browser QA verified:
  - Dashboard loads without `Failed to fetch`.
  - Review Leads loads current run `51`.
  - The QA lead displays the primary decision maker.
  - Other decision-maker candidates display with a source link.
  - `Approve as primary` updates the primary decision maker and shows a success toast.
  - Export page loads without `Failed to fetch`.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`
- Logs:
  - `.run/backend.log`
  - `.run/backend.err.log`
  - `.run/react_frontend.log`
  - `.run/react_frontend.err.log`

### Limitations

- Phase 3 does not follow personal LinkedIn URLs and does not scrape private profiles.
- Medium/low-confidence candidates are not used in generated messages unless the operator manually approves one as primary.
- Live QA used local seeded records to verify the UI/API path and did not spend Brave/API credits.

## 2026-05-16 - Improvement Plan V2 Phase 4: Modern React Dashboard UI Polish

### What Changed

- Rebuilt the React operator dashboard into a cleaner dark SaaS-style layout without changing backend search, Brave, export, or scoring logic.
- Split the previous React monolith into focused page/component/hook files:
  - Dashboard
  - Find Leads
  - Review Leads
  - Pipeline
  - Export
  - Runs
  - Memory
  - Settings
- Added reusable UI primitives for:
  - metric/KPI cards
  - badges
  - buttons with loading and disabled states
  - sortable tables
  - source toggle cards
  - modals
  - toast notifications
  - lead usefulness/tier badges
- Replaced the frontend CSS with a consistent dark design-token system using the Phase 4 palette:
  - background `#0E1116`
  - surfaces `#171B22` / `#1E232B`
  - borders `#262C36` / `#3A424E`
  - primary accent `#00D4A8`
  - secondary accent `#5B8DEF`
  - success/warning/danger/tier/meta/hot badge colors
- Added a collapsible sidebar with Lucide icons and backend status.
- Redesigned Dashboard with KPI cards, tier heatmap, last-run summary, and recent activity.
- Redesigned Find Leads into a four-step operator flow:
  - Market
  - Sources
  - Limits
  - Start
- Added live run progress styling with stage chips, target progress, Brave cost, and visible Pause/Resume/Stop controls.
- Redesigned Review Leads into a filter rail, lead list, and detail panel with:
  - decision-maker section
  - triggers section
  - contact section
  - pitch/action section
  - `Approve All` batch action
- Redesigned Export to make `Export this run only` explicit and show fresh-only messaging.
- Added keyboard shortcuts behind an opt-in Settings toggle:
  - `?` opens help
  - `g d`, `g f`, `g r`, `g p`
  - review actions for approve/reject/save later
- Added modal Escape/backdrop close behavior and focus handling.
- Fixed a live-QA layout bug where global `aside` styling caused Review filters to overlap action buttons.
- Fixed a live-QA control bug by disabling Pause/Resume/Stop while the run-start sequence is still creating the run plan.

### Purpose

This phase makes the current React frontend easier to operate daily without changing discovery behavior. The default workflow is now focused on finding leads, reviewing them, tracking manual outreach, and exporting clean current-run records while hiding technical detail unless the operator opens advanced areas.

### Files Affected

- `frontend/package.json`
- `frontend/package-lock.json`
- `frontend/src/api.js`
- `frontend/src/main.jsx`
- `frontend/src/styles.css`
- `frontend/src/data.js`
- `frontend/src/components/ui.jsx`
- `frontend/src/hooks/useAsync.js`
- `frontend/src/hooks/useToast.js`
- `frontend/src/hooks/useKeyboardShortcuts.js`
- `frontend/src/pages/Dashboard.jsx`
- `frontend/src/pages/FindLeads.jsx`
- `frontend/src/pages/Review.jsx`
- `frontend/src/pages/Pipeline.jsx`
- `frontend/src/pages/Export.jsx`
- `frontend/src/pages/Runs.jsx`
- `frontend/src/pages/Memory.jsx`
- `frontend/src/pages/Settings.jsx`
- `frontend/tests/e2e.mjs`
- `tests/test_phase4_react_ui_polish.py`
- `tests/test_phase17_react_frontend.py`

### Tests Added

- React structure tests for the split page/component layout.
- Dark theme token tests for the required color palette.
- Contrast checks for key color pairs.
- Tests that default sales-table fields do not expose technical labels.
- Tests that API-key status/key text is not exposed in the React UI.
- Tests that buttons expose loading/disabled patterns and no placeholder button contract is introduced.
- Tests that keyboard shortcuts are gated behind the Settings toggle.
- Tests that the Review layout and responsive CSS include 1280px/1024px safeguards.
- Updated React E2E smoke test to cover:
  - dashboard load
  - source cards
  - country/city dependent selection
  - start-run flow
  - current-run results
  - review filtering
  - approve action refresh
  - pipeline page
  - export preview

### Test Results

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
214 collected / 214 passed
```

React dashboard E2E smoke:

```text
React dashboard E2E smoke passed.
```

React production build:

```text
vite build passed.
```

### Live UI QA Result

- The in-app browser still blocks localhost with `ERR_BLOCKED_BY_CLIENT`, so live QA used Playwright against the real local FastAPI backend and React preview.
- Backend health passed on `http://127.0.0.1:8000`.
- React preview loaded successfully.
- Live QA used a bounded real run from the React UI:
  - country `United Arab Emirates`
  - city `Dubai`
  - target leads `1`
  - max Brave requests `1`
  - max runtime `1`
  - portals off
  - Meta Ad check off
  - run ID `54`
- Browser QA verified:
  - Dashboard KPI cards load with real backend data.
  - Dashboard `Tier 1 Ready` navigates into Review.
  - Country changes reset city options correctly.
  - Find Leads source cards render and source summary updates.
  - Start Lead Run creates/plans/starts a real backend run.
  - Stop shows a visible success toast after the run has started.
  - Review filter checkboxes work.
  - Pipeline page loads.
  - Export page defaults to `Export this run only` and shows old unchanged records excluded.
  - Settings shortcut modal opens and closes by Escape.
  - `g d` shortcut returns to Dashboard when shortcuts are enabled and focus is not inside an input.
  - 1024px viewport has no horizontal overflow.
  - No browser console errors or page errors were observed.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`
- Logs:
  - `.run/backend.log`
  - `.run/backend.err.log`
  - `.run/react_frontend.log`
  - `.run/react_frontend.err.log`

### Limitations

- This phase intentionally did not change backend lead discovery, Brave query logic, scoring, exports, or compliance rules.
- The old Streamlit UI remains in the repo, but new frontend work is in React only.
- Live QA used a one-request cap and stopped the test run after verifying the Start/Stop operator flow; it was not a production lead-generation run.

## 2026-05-16 - Improvement Plan V2 Phase 5: Robustness Sweep, Health Report, and Live Run Baseline

### What Changed

- Added a read-only backend Health Report service and API endpoint:
  - `GET /health/full-report`
  - backend API health
  - Brave usage today/month/selected run
  - lead counts by status
  - discovery channel performance
  - email verification stats
  - decision-maker coverage
  - last 10 activity errors
  - SQLite database size and last backup-like timestamp
- Added a React Health Report page under Settings and the main sidebar.
- Ran a real UAE/Dubai production-style lead session from the React frontend and documented the actual results.
- Fixed live-run output quality issues found during the sweep:
  - filtered false decision-maker phrases such as department/navigation text from final sales rows and messages
  - counted only valid decision-maker names in Health Report coverage
  - treated `Leading Real Estate Agency` as a generic SEO title and fell back to `Aeon Trisl` for `aeontrisl.com`
  - demoted property-specific WhatsApp links to `Review before contact`
  - excluded WhatsApp share links without a usable number from Sales Action export

### Purpose

This phase did not add new discovery behavior. It verifies the current system with live data, surfaces operational health in React, and fixes quality gaps that would make exported rows less usable for manual sales work.

### Files Affected

- `app/main.py`
- `app/services/health_report_service.py`
- `app/services/decision_maker_extractor.py`
- `app/services/export_service.py`
- `app/services/lead_validation_service.py`
- `frontend/src/api.js`
- `frontend/src/components/ui.jsx`
- `frontend/src/data.js`
- `frontend/src/main.jsx`
- `frontend/src/pages/HealthReport.jsx`
- `frontend/src/pages/Settings.jsx`
- `frontend/tests/e2e.mjs`
- `tests/test_health_report_service.py`
- `tests/test_phase17_react_frontend.py`
- `tests/test_phase4_react_ui_polish.py`
- `tests/test_decision_maker_extractor.py`
- `tests/test_export_flow.py`
- `tests/test_result_quality.py`
- `WORKLOG.md`

### Tests Added Or Updated

- Health Report service tests for:
  - backend/report status shape
  - lead status counts
  - email verification stats
  - valid decision-maker coverage only
  - recent error collection
- React structure tests for the Health Report page and Settings navigation.
- Export/result-quality tests for:
  - invalid decision-maker phrase filtering
  - SEO-title company-name fallback for `aeontrisl.com`
  - property-specific WhatsApp links requiring review
  - WhatsApp links without a number being excluded from Sales Action export
- React E2E smoke updated to include the Health Report route.

### Test Results

Focused quality and health tests:

```text
22 passed
19 passed
```

Main integration script:

```text
test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.
```

Full pytest:

```text
221 passed
```

React dashboard E2E:

```text
React dashboard E2E smoke passed.
```

React production build:

```text
vite build passed.
```

### Live Production-Style Run Results

- Run ID: `55`
- Market: `United Arab Emirates / Dubai`
- Niche: `Luxury developer + premium brokerage`
- Requested target leads: `50`
- Requested max Brave requests: `200`
- Effective configured Brave max per run: `50`
- Actual Brave requests used: `2`
- Estimated Brave cost for run: `$0.01`
- Runtime used: about `16.35 minutes`
- End status: `completed`
- Stop reason: `Max pages total reached`
- Tasks created: `250`
- Tasks completed: `2`
- Tasks failed: `0`
- Items reviewed: `17`
- Candidates found: `20`
- New records created: `12`
- Existing records updated: `14`
- Duplicates skipped: `18`
- Needs-review records: `9`
- Approved records: `3`
- Export-ready records: `12`
- Reactivated-hot records: `1`
- Portal seed count: `0`
- Active Meta ads count: `0`
- Timeout/failure count: `0`

Yield interpretation:

- The run produced usable records but did not reach the target of 50.
- Duplicate rate was high, so the market appears heavily researched.
- Recommended next action from yield report: change city/area/target type or use an updated-since-last-export workflow.

### Final Export Check

Generated Sales Action export:

```text
exports/sales_action_export_run_55_UnitedArabEmirates_Dubai_2026-05-16.csv
```

Final export summary after cleanup:

- Exported rows: `11`
- Ready to contact: `4`
- Review before contact: `7`
- Skipped bad-contact row: `1`
- Wrong-market rows found: `0`
- False decision-maker phrases found: `0`
- Technical/debug field names found: `0`
- API key text found: `0`
- Cooldown-only text found: `0`
- WhatsApp share link without number found: `0`

### Live UI QA Result

QA was performed against the live FastAPI backend and React frontend:

- Backend health: `http://127.0.0.1:8000/health` returned OK.
- React frontend: `http://127.0.0.1:5173` loaded successfully.
- Dashboard loaded KPI cards with real backend data.
- Settings opened the new Health Report.
- Health Report displayed Backend API, Brave Usage, Lead Status, Email Verification, Discovery Channel Performance, Recent Errors, and Database sections.
- Review page loaded filters and showed the empty needs-review state correctly when no current-run review rows remained.
- Export page loaded preview controls and kept the current-run export language.
- Find Leads loaded the four-step workflow and current-run results section.
- Keyboard shortcut help opened after enabling shortcuts.
- Browser console error count: `0`.
- No `Failed to fetch` state was observed during this QA pass.
- No API key or secret-like text appeared in the UI snapshot.

### Live Field Test Results

Manual outreach dogfooding is operator-only and was not performed by Codex. The app now has the Pipeline page to log:

- which 20 leads were contacted
- channel used
- bounce rate
- response rate
- pitch angle that worked
- junk-lead reason if a lead was bad

### Known Limitations

- Meta Ad Library checks failed safely because Facebook Ad Library URLs were blocked by robots policy. No bypass was attempted.
- Portal sources were enabled, but this run produced `portal_seed_count = 0`; current usable results came from search-backed discovery.
- Email verification found many unknown statuses and no deliverable count in this run. This can happen when SMTP checks are refused or inconclusive from the local network.
- The run ended on the configured page/item limit before the 4-hour max runtime and before reaching 50 leads.
- Requested 200 Brave requests were not used because the app's budget configuration still protects the run with a lower configured per-run cap.

### Current Server State

- Backend restarted and health checked: `http://127.0.0.1:8000`
- React frontend restarted and health checked: `http://127.0.0.1:5173`
