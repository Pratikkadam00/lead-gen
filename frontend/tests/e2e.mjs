import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import { chromium } from "playwright";

const PORT = Number(process.env.REACT_DASHBOARD_TEST_PORT || 5174);
const BASE_URL = `http://127.0.0.1:${PORT}`;
const FRONTEND_DIR = fileURLToPath(new URL("..", import.meta.url));

function spawnServer() {
  const command = process.platform === "win32" ? "npm.cmd" : "npm";
  const build = spawnSync(command, ["run", "build"], {
    cwd: FRONTEND_DIR,
    stdio: "inherit",
    env: { ...process.env, VITE_API_BASE_URL: "http://127.0.0.1:8000" },
    shell: process.platform === "win32",
  });
  if (build.status !== 0) {
    throw new Error("React dashboard build failed before E2E.");
  }
  const child = spawn(command, ["run", "preview", "--", "--host", "127.0.0.1", "--port", String(PORT)], {
    cwd: FRONTEND_DIR,
    stdio: ["ignore", "pipe", "pipe"],
    env: { ...process.env, VITE_API_BASE_URL: "http://127.0.0.1:8000" },
    shell: process.platform === "win32",
  });
  child.stdout.on("data", (chunk) => process.stdout.write(chunk));
  child.stderr.on("data", (chunk) => process.stderr.write(chunk));
  return child;
}

async function waitForServer() {
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(BASE_URL);
      if (response.ok) return;
    } catch {
      // server not ready yet
    }
    await delay(500);
  }
  throw new Error(`React dashboard did not start at ${BASE_URL}`);
}

function makeMockPayloads() {
  let approved = false;
  const goodRow = {
    "Lead ID": 44,
    Priority: "Reactivated Hot",
    Company: "Mock Estates",
    Website: "https://mockestates.example",
    Location: "United Arab Emirates / Dubai",
    "Business Type": "Real estate developer",
    "Business Entity Type": "Real estate developer",
    "Target Match": "Exact fit",
    "Contact Method": "Contact form",
    "Contact Details": "https://mockestates.example/contact",
    "Email Status": "Not Checked",
    "Contact Status": "Not contacted",
    "Why This Is A Good Lead": "Premium real estate company with a visible inquiry path.",
    "What To Check Before Contacting": "Nothing major. Ready for manual review.",
    "Best Next Action": "Submit a short inquiry through the website form.",
    "Lead Usefulness": "Review before contact",
    "Last Checked": "2026-05-15",
    Status: "needs_review",
  };

  return async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();

    const json = (payload) => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(payload),
    });

    if (path === "/health") return json({ status: "ok" });
    if (path === "/health/full-report") {
      return json({
        status: "Ready",
        backend: { status: "ok", mode: "local" },
        selected_run: { run_id: 101, status: "completed" },
        brave_usage: {
          enabled: true,
          requests_today: 3,
          cost_today: 0.015,
          requests_this_month: 88,
          cost_this_month: 0.44,
          requests_in_run: 2,
          cost_in_run: 0.01,
          monthly_budget_usd: 25,
          monthly_warning: "",
        },
        total_leads: 1,
        lead_status_counts: [{ status: "approved", count: 1 }],
        discovery_channel_performance: [{ channel: "brave", total_records: 1, useful_records: 1, rejected_records: 0, success_rate_percent: 100 }],
        email_verification: { emails_found: 1, deliverable: 1, bad: 0, risky: 0, unknown: 0, deliverable_percent: 100 },
        decision_maker_coverage: { tier_1_records: 1, tier_1_with_decision_maker: 1, coverage_percent: 100 },
        recent_errors: [],
        database: { path: "data/sales_agent.db", size_mb: 1.25, last_backup_at: "" },
      });
    }
    if (path === "/system/check") return json({ status: "Ready", checks: [] });
    if (path === "/brave/status") {
      return json({
        brave_enabled: true,
        requests_used_today: 3,
        estimated_cost_today: 0.015,
        monthly_budget_usd: 25,
        requests_used_this_month: 88,
      });
    }
    if (path === "/runs" && method === "GET") {
      return json({
        latest_run: { run_id: 101, status: "completed", country: "United Arab Emirates", city: "Dubai" },
        runs: [{ run_id: 101, run_name: "Dubai developer run", country: "United Arab Emirates", city: "Dubai", target_type: "developer / premium brokerage", status: "completed", started_at: "2026-05-15", completed_at: "2026-05-15", notes: "" }],
      });
    }
    if (path === "/runs" && method === "POST") {
      const body = await request.postDataJSON();
      if (!body.use_brave_search || !body.use_portal_directories || !body.use_meta_ad_library) {
        return route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({ detail: "Expected all source flags enabled by default." }) });
      }
      return json({ run_id: 101, run: { run_id: 101, status: "created" } });
    }
    if (path === "/runs/101/plan") return json({ tasks_created: 2, tasks: [] });
    if (path === "/runs/101/start") return json({ run_id: 101, accepted: true, job: { status: "running" } });
    if (path === "/runs/101/job/progress") {
      return json({ job: { status: "completed" }, progress: { tasks_completed: 2 }, summary: { export_ready_records: 1 } });
    }
    if (path === "/runs/101/results") {
      return json({ selected_run_id: 101, total: 1, rows: [goodRow], records: [] });
    }
    if (path === "/runs/101/yield-report") {
      return json({
        tasks_completed: 2,
        export_ready_records: 1,
        rejected_records: 0,
        duplicates_skipped: 0,
        reactivated_hot_count: 1,
        rejection_breakdown: { no_contact_path: 1 },
        recommended_next_action: "Review leads, then export this run.",
      });
    }
    if (path === "/review/queue") {
      return json({
        selected_run_id: 101,
        needs_review: { rows: approved ? [] : [goodRow] },
        approved_ready_to_export: { rows: approved ? [{ ...goodRow, Status: "approved", "Lead Usefulness": "Ready to contact" }] : [] },
        rejected: { rows: [] },
        empty_message: approved ? "No more new leads to review." : "",
      });
    }
    if (path === "/leads/44/review-action") {
      approved = true;
      return json({ lead_id: 44, lead: { id: 44, status: "approved" }, record: {} });
    }
    if (path === "/outreach/pipeline") {
      return json({
        summary: {
          total: 1,
          counts: {
            not_contacted: approved ? 1 : 0,
            contacted: approved ? 0 : 1,
            replied_interested: 0,
            replied_not_interested: 0,
            meeting_booked: 0,
            meeting_done: 0,
            closed_won: 0,
            closed_lost: 0,
            dead: 0,
          },
          groups: {
            not_contacted: approved ? [{ lead_id: 44, company: "Mock Estates", website: "https://mockestates.example", location: "United Arab Emirates / Dubai", contact_status: "not_contacted", outreach_count: 0 }] : [],
            contacted: approved ? [] : [{ lead_id: 44, company: "Mock Estates", website: "https://mockestates.example", location: "United Arab Emirates / Dubai", contact_status: "contacted", contact_channel_used: "email", last_contacted_at: "2026-05-15", outreach_count: 1 }],
            replied: [],
            meetings: [],
            closed: [],
          },
        },
        due_this_week: [{ lead_id: 44, company: "Mock Estates", website: "https://mockestates.example", location: "United Arab Emirates / Dubai", contact_status: "not_contacted", next_follow_up_at: "2026-05-18" }],
        stale_no_reply: [],
        recently_contacted: approved ? [] : [{ lead_id: 44, company: "Mock Estates", website: "https://mockestates.example", location: "United Arab Emirates / Dubai", contact_status: "contacted", contact_channel_used: "email", last_contacted_at: "2026-05-15" }],
      });
    }
    if (path === "/leads/44/outreach/log-contact") {
      return json({ lead_id: 44, lead: { id: 44, contact_status: "contacted", outreach_count: 1 } });
    }
    if (path === "/leads/44/outreach/log-reply") {
      return json({ lead_id: 44, lead: { id: 44, contact_status: "replied_interested" } });
    }
    if (path === "/leads/44/outreach/set-follow-up") {
      return json({ lead_id: 44, lead: { id: 44, next_follow_up_at: "2026-05-18T00:00:00+00:00" } });
    }
    if (path === "/leads/44/outreach/update-status") {
      return json({ lead_id: 44, lead: { id: 44, contact_status: "meeting_booked" } });
    }
    if (path === "/exports/preview") {
      const body = await request.postDataJSON();
      if (body.export_scope !== "current_run_only") {
        return route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({ detail: "Export scope was not current_run_only." }) });
      }
      if (body.only_not_contacted !== true) {
        return route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({ detail: "Expected Only Not Contacted filter by default." }) });
      }
      return json({ selected_count: 1, candidate_count: 1, selected_lead_ids: [44], preview: { total_records_selected: 1, already_contacted_records_skipped: 0 } });
    }
    if (path === "/exports/generate") {
      return json({ path: "exports/sales_action_export_run_101_Dubai.csv", summary: { total_exported: 1 } });
    }
    if (path === "/memory") {
      return json({ researched_domains: [], search_task_history: [], export_history: [], skipped_records: [] });
    }
    return route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: `Unhandled mock route ${method} ${path}` }) });
  };
}

async function assertVisible(page, text) {
  const locator = page.getByText(text, { exact: false }).filter({ visible: true }).first();
  await locator.waitFor({ state: "visible", timeout: 10000 });
}

async function main() {
  const server = spawnServer();
  let browser;
  try {
    await waitForServer();
    browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.route("http://127.0.0.1:8000/**", makeMockPayloads());
    await page.goto(BASE_URL);

    await assertVisible(page, "Sales Research Dashboard");
    const bodyBefore = await page.textContent("body");
    if (bodyBefore.includes("Old Estates")) throw new Error("Old lead leaked before a run was selected.");
    if (bodyBefore.includes("API key configured") || bodyBefore.includes("brave_********")) {
      throw new Error("API key status or masked key leaked into React UI.");
    }

    await page.getByRole("navigation").getByRole("button", { name: "Export" }).click();
    await assertVisible(page, "Sales Action CSV");
    await assertVisible(page, "Sales Action DOCX");
    await assertVisible(page, "Internal Debug CSV");
    await assertVisible(page, "Selected Run");
    await assertVisible(page, "101");
    await assertVisible(page, "Records to export");

    await page.getByRole("button", { name: "Find Leads" }).click();
    await assertVisible(page, "Start Lead Run");
    await page.getByLabel("Country").selectOption("India");
    const indiaCityValue = await page.getByLabel("City / Area").inputValue();
    if (indiaCityValue !== "Mumbai") throw new Error(`Changing country to India did not reset city to Mumbai. Got ${indiaCityValue}`);
    await page.getByLabel("City / Area").selectOption("Pune");
    await page.getByLabel("Country").selectOption("United States");
    const usaCityValue = await page.getByLabel("City / Area").inputValue();
    if (usaCityValue !== "New York City") throw new Error(`Changing country to United States did not reset city to New York City. Got ${usaCityValue}`);
    await page.getByLabel("Country").selectOption("United Arab Emirates");
    const uaeCityValue = await page.getByLabel("City / Area").inputValue();
    if (uaeCityValue !== "Dubai") throw new Error(`Changing country back to UAE did not reset city to Dubai. Got ${uaeCityValue}`);
    await page.locator(".sourceCard").filter({ hasText: "Brave Search" }).waitFor({ state: "visible", timeout: 10000 });
    await page.locator(".sourceCard").filter({ hasText: "Portals" }).waitFor({ state: "visible", timeout: 10000 });
    await page.locator(".sourceCard").filter({ hasText: "Meta Ad Check" }).waitFor({ state: "visible", timeout: 10000 });
    await assertVisible(page, "Sources selected: Brave Search + Portal directories + Meta active-ads check");
    await page.getByLabel("Target Leads").fill("");
    const emptyTargetLeads = await page.getByLabel("Target Leads").inputValue();
    if (emptyTargetLeads !== "") throw new Error(`Target Leads should allow temporary empty edit state. Got ${emptyTargetLeads}`);
    await page.getByLabel("Target Leads").fill("50");
    const targetLeadsValue = await page.getByLabel("Target Leads").inputValue();
    if (targetLeadsValue !== "50") throw new Error(`Target Leads should accept 50 without stuck minimum. Got ${targetLeadsValue}`);
    await page.getByLabel("Max Brave Requests").fill("");
    const emptyMaxRequests = await page.getByLabel("Max Brave Requests").inputValue();
    if (emptyMaxRequests !== "") throw new Error(`Max Brave Requests should allow temporary empty edit state. Got ${emptyMaxRequests}`);
    await page.getByLabel("Max Brave Requests").fill("100");
    const maxRequestsValue = await page.getByLabel("Max Brave Requests").inputValue();
    if (maxRequestsValue !== "100") throw new Error(`Max Brave Requests should accept 100 without stuck minimum. Got ${maxRequestsValue}`);
    await page.getByRole("button", { name: "Start Lead Run" }).click();
    await assertVisible(page, "Results from this run");
    await assertVisible(page, "Mock Estates");
    await assertVisible(page, "Reactivated Hot");
    await assertVisible(page, "Exact fit");
    const findBody = await page.textContent("body");
    if (findBody.includes("validation_status") || findBody.includes("contact_path_quality") || findBody.includes("score JSON")) {
      throw new Error("Technical field leaked into Find Leads table.");
    }

    await page.reload();
    await assertVisible(page, "Sales Research Dashboard");
    await page.getByRole("navigation").getByRole("button", { name: "Review Leads" }).click();
    await assertVisible(page, "Current Run ID 101");
    await assertVisible(page, "Needs Review");
    await page.getByLabel("Reactivated Hot").check();
    await assertVisible(page, "Mock Estates");
    await page.getByRole("button", { name: "Approve All" }).waitFor({ state: "visible", timeout: 10000 });
    await assertVisible(page, "Mock Estates");
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await assertVisible(page, "Approved");
    await assertVisible(page, "No more new leads to review.");
    await assertVisible(page, "Approved / Ready to Export");

    await page.getByRole("navigation").getByRole("button", { name: "Pipeline" }).click();
    await page.getByRole("heading", { name: "Pipeline" }).waitFor({ state: "visible", timeout: 10000 });
    await assertVisible(page, "Manual tracking only");
    await assertVisible(page, "Due This Week");
    await assertVisible(page, "Mock Estates");
    await page.getByRole("button", { name: "Log Contact" }).click();
    await assertVisible(page, "Selected action updates local CRM status only.");
    await page.getByRole("button", { name: "Save Pipeline Update" }).click();
    await assertVisible(page, "Contact logged");

    await page.getByRole("button", { name: "Export" }).click();
    await assertVisible(page, "Selected export option: Export this run only");
    await assertVisible(page, "Only export Not Contacted leads");
    await assertVisible(page, "Old unchanged records excluded");
    const exportBody = await page.textContent("body");
    if (exportBody.includes("Send Email") || exportBody.includes("Send WhatsApp") || exportBody.includes("Auto outreach")) {
      throw new Error("Automatic outreach action leaked into React UI.");
    }

    await page.getByRole("navigation").getByRole("button", { name: "Health Report" }).click();
    await assertVisible(page, "Health Report");
    await assertVisible(page, "Backend API");
    await assertVisible(page, "Discovery Channel Performance");

    console.log("React dashboard E2E smoke passed.");
  } finally {
    if (browser) await browser.close();
    if (process.platform === "win32" && server.pid) {
      spawnSync("taskkill.exe", ["/PID", String(server.pid), "/T", "/F"], { stdio: "ignore" });
    } else {
      server.kill();
    }
    if (server.stdout) server.stdout.destroy();
    if (server.stderr) server.stderr.destroy();
  }
}

main().then(() => {
  process.exit(0);
}).catch((error) => {
  console.error(error);
  process.exit(1);
});
