const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function isNetworkFetchError(error) {
  const message = String(error?.message || error || "").toLowerCase();
  return error instanceof TypeError || message.includes("failed to fetch") || message.includes("networkerror");
}

async function requestOnce(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const payload = await response.json();
      detail = payload.detail || detail;
    } catch {
      detail = await response.text();
    }
    throw new Error(detail || `Request failed: ${response.status}`);
  }
  if (response.status === 204) return {};
  return response.json();
}

async function request(path, options = {}) {
  const method = String(options.method || "GET").toUpperCase();
  const retryable = method === "GET";
  let lastError;
  for (let attempt = 0; attempt < (retryable ? 3 : 1); attempt += 1) {
    try {
      return await requestOnce(path, options);
    } catch (error) {
      lastError = error;
      if (!retryable || !isNetworkFetchError(error) || attempt === 2) break;
      await sleep(450 * (attempt + 1));
    }
  }
  if (isNetworkFetchError(lastError)) {
    throw new Error(`Backend API is not reachable at ${API_BASE}. Start or restart the backend, then reload this page.`);
  }
  throw lastError;
}

export const api = {
  health: () => request("/health"),
  fullHealthReport: (runId) => request(runId ? `/health/full-report?run_id=${runId}` : "/health/full-report"),
  systemCheck: () => request("/system/check"),
  braveStatus: (runId) => request(runId ? `/brave/status?run_id=${runId}` : "/brave/status"),
  runs: () => request("/runs?include_legacy=false&limit=50"),
  createRun: (payload) => request("/runs", { method: "POST", body: JSON.stringify(payload) }),
  createPlan: (runId) => request(`/runs/${runId}/plan`, { method: "POST", body: JSON.stringify({}) }),
  startRun: (runId) => request(`/runs/${runId}/start`, { method: "POST", body: JSON.stringify({ confirmed: true }) }),
  pauseRun: (runId) => request(`/runs/${runId}/pause`, { method: "POST", body: JSON.stringify({}) }),
  resumeRun: (runId) => request(`/runs/${runId}/resume`, { method: "POST", body: JSON.stringify({}) }),
  stopRun: (runId) => request(`/runs/${runId}/stop`, { method: "POST", body: JSON.stringify({}) }),
  runProgress: (runId) => request(`/runs/${runId}/job/progress`),
  runResults: (runId, resultFilter = "all") => request(`/runs/${runId}/results?result_filter=${encodeURIComponent(resultFilter)}&include_records=false`),
  runYield: (runId) => request(`/runs/${runId}/yield-report`),
  reviewQueue: (runId) => request(runId ? `/review/queue?run_id=${runId}&scope=current_run` : "/review/queue?scope=latest_run"),
  reviewAction: (leadId, action) => request(`/leads/${leadId}/review-action`, {
    method: "POST",
    body: JSON.stringify({ action, notes: `Reviewed from React dashboard: ${action}` }),
  }),
  approveDecisionMaker: (leadId, payload) => request(`/leads/${leadId}/decision-maker/approve-primary`, {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  pipeline: () => request("/outreach/pipeline"),
  logContact: (leadId, payload) => request(`/leads/${leadId}/outreach/log-contact`, {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  logReply: (leadId, payload) => request(`/leads/${leadId}/outreach/log-reply`, {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  setFollowUp: (leadId, payload) => request(`/leads/${leadId}/outreach/set-follow-up`, {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  updateOutreachStatus: (leadId, payload) => request(`/leads/${leadId}/outreach/update-status`, {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  exportPreview: (payload) => request("/exports/preview", { method: "POST", body: JSON.stringify(payload) }),
  generateExport: (payload) => request("/exports/generate", { method: "POST", body: JSON.stringify(payload) }),
  memory: (payload) => request("/memory", { method: "POST", body: JSON.stringify(payload || {}) }),
};
