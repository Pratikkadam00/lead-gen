import React, { useEffect, useMemo, useState } from "react";
import { Globe2, Megaphone, Pause, Play, Search, Square, Store, TimerReset } from "lucide-react";
import { api } from "../api.js";
import { MARKET_OPTIONS, cityOptionsFor, defaultCityFor } from "../data.js";
import { Button, Card, DataTable, EmptyState, ErrorState, KpiCard, PageHeader, ProgressBar, SectionHeader, Skeleton, SourceToggle, StatusBadge } from "../components/ui.jsx";

const TERMINAL_STATES = new Set(["completed", "failed", "paused", "stopped_by_user", "cancelled"]);

function digitsOnly(value) {
  return String(value ?? "").replace(/\D/g, "");
}

function normalizePositiveInteger(value, fallback) {
  const numeric = Number(digitsOnly(value));
  return Number.isFinite(numeric) && numeric > 0 ? numeric : fallback;
}

function stageFor(progress) {
  const status = String(progress?.job?.status || progress?.progress?.run_status || "").toLowerCase();
  if (status === "completed") return "Scoring";
  if ((progress?.progress?.items_processed || 0) > 0) return "Enriching";
  if ((progress?.progress?.tasks_completed || 0) > 0) return "Verifying";
  return "Searching";
}

export function FindLeads({ currentRunId, setCurrentRunId, setPage, pushToast }) {
  const [country, setCountry] = useState("United Arab Emirates");
  const [city, setCity] = useState("Dubai");
  const [targetType, setTargetType] = useState("developer / premium brokerage");
  const [targetLeads, setTargetLeads] = useState("10");
  const [maxRequests, setMaxRequests] = useState("20");
  const [runtime, setRuntime] = useState("10");
  const [useBraveSearch, setUseBraveSearch] = useState(true);
  const [usePortalDirectories, setUsePortalDirectories] = useState(true);
  const [useMetaAdLibrary, setUseMetaAdLibrary] = useState(true);
  const [results, setResults] = useState([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [startedRunId, setStartedRunId] = useState(null);
  const [resultFilter, setResultFilter] = useState("all");
  const [progress, setProgress] = useState(null);
  const [runningAction, setRunningAction] = useState("");
  const [loadingResults, setLoadingResults] = useState(false);
  const [creatingRun, setCreatingRun] = useState(false);
  const cityOptions = useMemo(() => cityOptionsFor(country), [country]);
  const runId = creatingRun ? null : (startedRunId || currentRunId);
  const targetForProgress = normalizePositiveInteger(progress?.progress?.target_verified_leads || targetLeads, 1);
  const progressValue = Math.min(100, ((results.length || 0) / Math.max(1, targetForProgress)) * 100);
  const runState = progress?.job?.run_status || progress?.job?.status || progress?.progress?.run_status || "";
  const braveUsed = Number(progress?.progress?.queries_used || 0);
  const braveCap = Number(progress?.progress?.max_search_queries || maxRequests || 0);

  function handleCountryChange(nextCountry) {
    setCountry(nextCountry);
    setCity(defaultCityFor(nextCountry));
  }

  async function loadResults(nextRunId = runId, nextFilter = resultFilter) {
    if (!nextRunId) return;
    if (!results.length) setLoadingResults(true);
    try {
      const payload = await api.runResults(nextRunId, nextFilter);
      setResults(payload.rows || []);
    } finally {
      setLoadingResults(false);
    }
  }

  async function loadProgress(nextRunId = runId) {
    if (!nextRunId) return null;
    const payload = await api.runProgress(nextRunId);
    setProgress(payload);
    return payload;
  }

  useEffect(() => {
    if (!runId) {
      setResults([]);
      setProgress(null);
      setLoadingResults(false);
      return undefined;
    }
    let alive = true;
    async function loadSelectedRun() {
      try {
        if (!results.length) setLoadingResults(true);
        const [resultPayload, progressPayload] = await Promise.all([
          api.runResults(runId, resultFilter),
          api.runProgress(runId).catch(() => null),
        ]);
        if (!alive) return;
        setResults(resultPayload.rows || []);
        if (progressPayload) setProgress(progressPayload);
      } catch (err) {
        if (!alive) return;
        setError(err.message || String(err));
      } finally {
        if (alive) setLoadingResults(false);
      }
    }
    loadSelectedRun();
    return () => {
      alive = false;
    };
  }, [runId, resultFilter]);

  useEffect(() => {
    if (!startedRunId) return undefined;
    let alive = true;
    let timer = null;
    async function poll() {
      try {
        const payload = await loadProgress(startedRunId);
        await loadResults(startedRunId);
        if (!alive) return;
        const state = payload?.job?.status || payload?.progress?.run_status || "running";
        setStatus(`Run ${startedRunId}: ${state}`);
        if (!TERMINAL_STATES.has(String(state).toLowerCase())) {
          timer = window.setTimeout(poll, 3500);
        } else {
          pushToast?.(`Run ${startedRunId} ${String(state).replaceAll("_", " ")}`, state === "completed" ? "success" : "info");
        }
      } catch (err) {
        if (alive) {
          setError(err.message || String(err));
          pushToast?.(err.message || String(err), "danger");
          timer = window.setTimeout(poll, 7000);
        }
      }
    }
    timer = window.setTimeout(poll, 1500);
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [startedRunId]);

  async function startRun() {
    setError("");
    if (!useBraveSearch && !usePortalDirectories) {
      setError("Select Brave Search, Portal directories, or both before starting a run.");
      return;
    }
    setRunningAction("start");
    setCreatingRun(true);
    setStatus("Creating run...");
    setStartedRunId(null);
    setCurrentRunId(null);
    setProgress(null);
    setResults([]);
    try {
      const safeTargetLeads = normalizePositiveInteger(targetLeads, 10);
      const safeMaxRequests = normalizePositiveInteger(maxRequests, 20);
      const safeRuntime = normalizePositiveInteger(runtime, 10);
      setTargetLeads(String(safeTargetLeads));
      setMaxRequests(String(safeMaxRequests));
      setRuntime(String(safeRuntime));
      const created = await api.createRun({
        run_name: `${country} ${city} ${targetType}`,
        country,
        city: city === "Any city" ? "" : city,
        niche: "real estate",
        target_type: targetType,
        high_ticket_mode: true,
        research_depth: "deep",
        target_verified_leads: safeTargetLeads,
        max_search_queries: safeMaxRequests,
        max_pages_total: 150,
        max_runtime_minutes: safeRuntime,
        max_tasks_per_run: safeMaxRequests,
        max_items_per_run: 150,
        delay_between_searches_seconds: 1,
        delay_between_tasks_seconds: 1,
        delay_between_items_seconds: 0.5,
        task_timeout_seconds: Math.max(30, Math.min(180, safeRuntime * 60)),
        item_timeout_seconds: Math.max(30, Math.min(90, safeRuntime * 30)),
        use_brave_search: useBraveSearch,
        use_portal_directories: usePortalDirectories,
        use_meta_ad_library: useMetaAdLibrary,
        status: "created",
        notes: "Created from React dashboard.",
      });
      const nextRunId = Number(created.run_id);
      setCurrentRunId(nextRunId);
      setStartedRunId(nextRunId);
      setCreatingRun(false);
      setStatus("Creating search plan...");
      await api.createPlan(nextRunId);
      setStatus("Starting background run...");
      await api.startRun(nextRunId);
      pushToast?.(`Run ${nextRunId} started`, "success");
      setStatus(`Run ${nextRunId} started. Loading saved records from this run only.`);
      await loadResults(nextRunId, resultFilter);
    } catch (err) {
      setError(err.message || String(err));
      pushToast?.(err.message || String(err), "danger");
    } finally {
      setCreatingRun(false);
      setRunningAction("");
    }
  }

  async function runControl(action) {
    if (!runId) return;
    setRunningAction(action);
    try {
      if (action === "pause") await api.pauseRun(runId);
      if (action === "resume") await api.resumeRun(runId);
      if (action === "stop") await api.stopRun(runId);
      await loadProgress(runId);
      await loadResults(runId);
      pushToast?.(`Run ${action} requested`, "success");
    } catch (err) {
      setError(err.message || String(err));
      pushToast?.(err.message || String(err), "danger");
    } finally {
      setRunningAction("");
    }
  }

  return (
    <main>
      <PageHeader title="Find Leads" subtitle="Use a guided, bounded run. Start small, watch progress, then review saved records from this run only.">
        <StatusBadge tone="info">No old leads shown by default</StatusBadge>
      </PageHeader>
      <ErrorState error={error} onRetry={() => { setError(""); if (runId) loadResults(runId).catch((err) => setError(err.message)); }} />

      <div className="stepGrid">
        <Card>
          <span className="stepLabel">Step 1</span>
          <h2>Market</h2>
          <div className="formGrid two">
            <label>Country<select value={country} onChange={(event) => handleCountryChange(event.target.value)}>{Object.keys(MARKET_OPTIONS).map((item) => <option key={item}>{item}</option>)}</select></label>
            <label>City / Area<select value={city} onChange={(event) => setCity(event.target.value)}>{cityOptions.map((item) => <option key={item}>{item}</option>)}</select></label>
            <label>Niche<input value="real estate" readOnly title="This operator dashboard is configured for high-ticket real estate." /></label>
            <label>Target Type<select value={targetType} onChange={(event) => setTargetType(event.target.value)}><option>developer / premium brokerage</option><option>real estate developer</option><option>premium brokerage</option><option>project marketing company</option></select></label>
          </div>
        </Card>
        <Card>
          <span className="stepLabel">Step 2</span>
          <h2>Sources</h2>
          <div className="sourceGrid">
            <SourceToggle checked={useBraveSearch} onChange={setUseBraveSearch} title="Brave Search" body="Metered live public discovery." icon={Search} />
            <SourceToggle checked={usePortalDirectories} onChange={setUsePortalDirectories} title="Portals" body="Public portal directories where available." icon={Store} />
            <SourceToggle checked={useMetaAdLibrary} onChange={setUseMetaAdLibrary} title="Meta Ad Check" body="Active-ads signal for strong candidates." icon={Megaphone} />
          </div>
          <div className="notice">
            Sources selected: {[
              useBraveSearch ? "Brave Search" : "",
              usePortalDirectories ? "Portal directories" : "",
              useMetaAdLibrary ? "Meta active-ads check" : "",
            ].filter(Boolean).join(" + ") || "None"}
          </div>
        </Card>
        <Card>
          <span className="stepLabel">Step 3</span>
          <h2>Limits</h2>
          <div className="formGrid three">
            <label>Target Leads<input type="text" inputMode="numeric" value={targetLeads} onChange={(event) => setTargetLeads(digitsOnly(event.target.value))} onBlur={() => setTargetLeads(String(normalizePositiveInteger(targetLeads, 10)))} /></label>
            <label>Max Brave Requests<input type="text" inputMode="numeric" value={maxRequests} onChange={(event) => setMaxRequests(digitsOnly(event.target.value))} onBlur={() => setMaxRequests(String(normalizePositiveInteger(maxRequests, 20)))} /></label>
            <label>Max Runtime Minutes<input type="text" inputMode="numeric" value={runtime} onChange={(event) => setRuntime(digitsOnly(event.target.value))} onBlur={() => setRuntime(String(normalizePositiveInteger(runtime, 10)))} /></label>
          </div>
          <p className="muted">Estimate: {maxRequests || 0} Brave requests - ${(Number(maxRequests || 0) * 0.005).toFixed(2)} max. Existing budget rules still apply.</p>
        </Card>
        <Card className="startCard">
          <span className="stepLabel">Step 4</span>
          <h2>Start</h2>
          <p className="muted">The run saves progress continuously and avoids already researched/exported records.</p>
          <Button variant="primary" icon={Play} loading={runningAction === "start"} onClick={startRun}>Start Lead Run</Button>
        </Card>
      </div>

      <Card>
        <SectionHeader title="Live Run Monitor" subtitle={runId ? `Run ID ${runId}` : "Start a run to see live progress."}>
          <Button icon={Pause} disabled={!runId || runningAction === "start"} disabledReason={runningAction === "start" ? "Wait until the run start finishes" : "Start a run first"} loading={runningAction === "pause"} onClick={() => runControl("pause")}>Pause</Button>
          <Button icon={Play} disabled={!runId || runningAction === "start"} disabledReason={runningAction === "start" ? "Wait until the run start finishes" : "Start a run first"} loading={runningAction === "resume"} onClick={() => runControl("resume")}>Resume</Button>
          <Button variant="danger" icon={Square} disabled={!runId || runningAction === "start"} disabledReason={runningAction === "start" ? "Wait until the run start finishes" : "Start a run first"} loading={runningAction === "stop"} onClick={() => runControl("stop")}>Stop</Button>
        </SectionHeader>
        <div className="stageRail">
          {["Searching", "Verifying", "Enriching", "Scoring"].map((stage) => <span className={stageFor(progress) === stage ? "active" : ""} key={stage}>{stage}</span>)}
        </div>
        <ProgressBar value={progressValue} label="Progress toward target" />
        <div className="grid four">
          <KpiCard title="Candidates" value={progress?.progress?.items_processed ?? results.length} icon={Globe2} />
          <KpiCard title="Verified" value={progress?.progress?.verified_leads_found ?? 0} tone="success" />
          <KpiCard title="Ready / Review" value={results.filter((row) => String(row["Lead Usefulness"] || "").includes("Ready") || String(row["Lead Usefulness"] || "").includes("Review")).length} tone="warning" />
          <KpiCard title="Brave Used" value={`${braveUsed}/${braveCap || maxRequests}`} subtitle={`$${(braveUsed * 0.005).toFixed(2)} spent`} icon={TimerReset} />
        </div>
        {status || runState ? <div className="notice">{status || `Run ${runId}: ${String(runState).replaceAll("_", " ")}`}</div> : null}
      </Card>

      <Card>
        <SectionHeader title="Results from this run" subtitle={runId ? `Saved locally under Run ID ${runId}.` : "No active search on this page yet."}>
          <Button onClick={() => { if (runId) loadResults(runId).catch((err) => setError(err.message)); }} disabled={!runId} disabledReason="Start or select a run first">Refresh</Button>
        </SectionHeader>
        {runId ? (
          <label className="compactSelect">Results filter
            <select value={resultFilter} onChange={(event) => {
              const next = event.target.value;
              setResultFilter(next);
              if (runId) loadResults(runId, next).catch((err) => setError(err.message));
            }}>
              <option value="all">All results from this run</option>
              <option value="needs_review">Needs review</option>
              <option value="ready_to_export">Ready to export</option>
              <option value="existing_reused">Existing reused</option>
              <option value="rejected_skipped">Rejected/skipped</option>
            </select>
          </label>
        ) : null}
        {runId ? (
          loadingResults ? <Skeleton rows={5} /> : <DataTable rows={results} />
        ) : <EmptyState title="Start a lead run" body="Old records are not shown here unless you explicitly open a run." />}
        <div className="actions">
          <Button onClick={() => setPage("Review Leads")}>Review these leads</Button>
          <Button onClick={() => setPage("Export")}>Export this run</Button>
          <Button onClick={() => { setStartedRunId(null); setCurrentRunId(null); setProgress(null); setResults([]); setStatus(""); }}>Start another search</Button>
        </div>
      </Card>
    </main>
  );
}
