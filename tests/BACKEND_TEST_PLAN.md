# Backend Reliability And Regression Test Plan

This plan describes the backend behavior that must stay reliable as the CRM-style sales research system evolves. Default tests must use mocks, stubs, fixtures, and local SQLite databases only. They must not call live providers or expose secrets.

## Configuration And Secrets

- Verify environment configuration loads safely.
- Verify missing optional provider keys do not crash the app.
- Verify configured provider keys are detected but always masked.
- Verify full secret values never appear in logs, API status payloads, exports, errors, or test output.
- Verify `.env.example` uses empty placeholders only and `.env` is ignored by git.
- Verify monthly, daily, run, task, and lead request limits load correctly.
- Verify invalid config values fall back safely or return clear non-secret errors.

## Research Run Lifecycle

- Create runs with unique IDs and saved inputs.
- Read active/latest/selected run consistently.
- Transition run state through created, running, paused, resumed, stopped, and completed.
- Store completion timestamps and notes.
- Update progress counters and checkpoints.
- Preserve selected/current run context for downstream review/export logic.

## Search Task Queue

- Create search plans and tasks tied to the correct run.
- Prevent duplicate final queries in the same run.
- Select the next task without repeating completed, paused, cooldown, or exhausted tasks.
- Respect retry limits and retry-pending state.
- Support priority changes and balanced task rotation.
- Calculate task quality scores consistently.

## Controlled Execution

- Start processing from pending tasks.
- Save records under the correct run.
- Save partial results at runtime/item/task limits.
- Checkpoint after each task and item.
- Merge duplicate candidates instead of creating duplicate rows.
- Reuse existing saved records when memory/cooldown allows.
- Resume interrupted runs without repeating completed work.
- Handle one item timeout or failure without crashing the whole run.

## Result Quality Gates

- Valid businesses with official websites and usable public business contact paths become reviewable.
- Records without usable contact routes do not become ready.
- Wrong-market rows are blocked from selected-run sales exports.
- Aggregator/listicle/article pages stay rejected or internal-only.
- Generic company names, invalid phone-like strings, unrelated email domains, and weak target matches require review or rejection.
- Same-domain contact values and official contact forms can be trusted when the rest of the record passes quality gates.
- Human-facing tables use plain English, not raw technical fields.

## Deduplication And Memory

- Same normalized domain merges into one canonical record.
- Similar company/domain matches merge where appropriate.
- Duplicate child rows are not exported.
- Stronger new data can upgrade old system-generated rejections.
- Manual rejection, archived, and do-not-export decisions are preserved.
- Existing reusable records are shown as reused instead of hidden behind cooldown-only output.
- Repeated known records do not waste provider requests when reusable data exists.

## Cooldown Rules

- Complete known records are reused, not displayed as blank skipped rows.
- Cooldown-only rows stay out of human-facing exports.
- Recoverable rejections get temporary cooldowns.
- Permanent rejection reasons are never automatically requeued.
- Manual cooldown clearing does not delete saved records.
- Tier 1 freshness rechecks are low effort when configured.
- Yield reports include rejection/cooldown breakdowns.

## Review Actions

- Needs-review records appear in the review queue.
- Approval moves records out of needs-review and into ready/exportable groups.
- Reject, save-for-later, archive, and do-not-export actions update workflow visibility.
- Removing do-not-export restores eligibility only when quality gates pass.
- Refreshed results do not show stale state after a review action.

## Export Flow

- Export preview returns records for the selected run only by default.
- Current-run exports do not include unrelated old records.
- Never-exported and updated-since-last-export scopes select only matching qualified records.
- Selected-record exports include only selected IDs.
- Full re-export requires explicit confirmation.
- Rejected, archived, duplicate child, do-not-export, invalid contact, and wrong-market rows are excluded by default.
- Exported rows receive timestamps, export IDs, and incremented export counts.
- Export file names include run ID/date context.
- Sales/action exports use plain-English columns and contain no secrets or raw technical errors.

## Usage And Budget Limits

- Provider requests increment usage by one per call.
- Estimated cost is calculated from configured cost per request.
- Per-run, per-day, per-task, per-lead, monthly soft, and monthly hard-stop limits are enforced.
- Repeated queries and reusable known records do not spend extra requests.
- Failed/rate-limited/timeout provider calls are recorded without leaking secrets.
- Retry behavior is bounded and does not loop forever.

## Error Handling

- Missing provider keys return clear non-secret errors.
- Invalid provider responses, timeouts, malformed candidates, export write issues, and database errors fail safely.
- One failed item does not crash a run.
- User-facing errors are plain English.
- Internal/debug details remain internal only.

## User-Facing Output

Default sales/action rows should contain fields such as:

- Company
- Website
- Location
- Business Type
- Contact Method
- Contact Details
- Why This Is A Good Lead
- What To Check Before Contacting
- Best Next Action
- Lead Usefulness
- Last Checked

They must not contain:

- Raw score JSON
- Internal status codes
- Raw traceback
- Secret values
- Raw technical failure messages
- Cooldown-only messages
- Invalid person-name values
- Invalid phone-like values

## End-To-End Mocked Backend Flow

A full mocked backend test should prove:

- Run creation and planning.
- Mocked provider results become candidates only.
- Valid candidates are saved.
- Bad candidates are rejected.
- Existing records are reused.
- Duplicates merge.
- Review actions update state.
- Export preview and generation include only qualified current-run records.
- Usage accounting is updated.
- No secrets or technical wording leak.

## Live Smoke Tests

Live provider smoke tests stay separate under `scripts/` and require explicit user commands. They must use very low request limits, print masked config only, and report truthful pass/fail results.

## Worklog Requirement

Every backend test phase must update `WORKLOG.md` with:

- Test plan changes.
- Test files added or updated.
- Bugs found and fixed.
- Commands run.
- Results.
- Known gaps.
