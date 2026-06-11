import React from "react";
import { Activity, BarChart3, CalendarClock, Flame, Megaphone } from "lucide-react";
import { api } from "../api.js";
import { useAsync } from "../hooks/useAsync.js";
import { Button, Card, DataTable, EmptyState, ErrorState, KpiCard, PageHeader, ProgressBar, Skeleton, StatusBadge } from "../components/ui.jsx";

export function Dashboard({ currentRunId, setPage, setReviewFilter }) {
  const runs = useAsync(api.runs, []);
  const brave = useAsync(() => api.braveStatus(currentRunId), [currentRunId]);
  const pipeline = useAsync(api.pipeline, []);
  const queue = useAsync(() => currentRunId ? api.reviewQueue(currentRunId) : Promise.resolve(null), [currentRunId]);
  const yieldReport = useAsync(() => currentRunId ? api.runYield(currentRunId) : Promise.resolve(null), [currentRunId]);
  const latest = runs.data?.latest_run || {};
  const readyCount = queue.data?.approved_ready_to_export?.rows?.length || 0;
  const reviewCount = queue.data?.needs_review?.rows?.length || 0;
  const dueCount = pipeline.data?.due_this_week?.length || 0;
  const activeAds = yieldReport.data?.active_meta_ads_count || 0;
  const rejectedCount = yieldReport.data?.rejected_records || 0;
  const rawTotalTier = readyCount + reviewCount + rejectedCount;
  const totalTier = Math.max(1, rawTotalTier);
  const recentRows = [
    ...(queue.data?.needs_review?.rows || []).slice(0, 5).map((row) => ({ Event: "Needs review", Company: row.Company, Detail: row["Best Next Action"] })),
  ].slice(0, 10);

  return (
    <main className="dashboardPage">
      <PageHeader
        title="Sales Research Dashboard"
        subtitle="A focused operator surface for finding, reviewing, tracking, and exporting high-ticket real estate leads."
      >
        <StatusBadge tone="success">Manual outreach only</StatusBadge>
      </PageHeader>
      <ErrorState error={runs.error || brave.error || pipeline.error || queue.error || yieldReport.error} />
      {runs.loading ? <Skeleton rows={4} /> : (
        <div className="grid four">
          <KpiCard title="Tier 1 Ready" value={readyCount} subtitle="Click to review approved leads" tone="tier1" icon={Flame} onClick={() => { setReviewFilter("approved"); setPage("Review Leads"); }} />
          <KpiCard title="New This Week" value={yieldReport.data?.new_records_created ?? latest.new_records_created ?? 0} subtitle="From latest/current run" tone="success" icon={Activity} />
          <KpiCard title="Due Follow-ups" value={dueCount} subtitle="Manual follow-ups due" tone="warning" icon={CalendarClock} onClick={() => setPage("Pipeline")} />
          <KpiCard title="Currently Running Ads" value={activeAds} subtitle="Meta-confirmed count" tone="meta" icon={Megaphone} />
        </div>
      )}

      <div className="dashboardGrid">
        <Card className="dashboardPrimaryCard">
          <div className="sectionLine">
            <div>
              <h2>Lead Tier Heatmap</h2>
              <p className="muted">Current run quality distribution.</p>
            </div>
            <Button onClick={() => setPage("Review Leads")}>Open Review</Button>
          </div>
          {rawTotalTier > 0 ? (
            <div className="heatmap">
              {readyCount > 0 ? <span className="tier1" style={{ width: `${(readyCount / totalTier) * 100}%` }}>Tier 1 {readyCount}</span> : null}
              {reviewCount > 0 ? <span className="tier2" style={{ width: `${(reviewCount / totalTier) * 100}%` }}>Review {reviewCount}</span> : null}
              {rejectedCount > 0 ? <span className="reject" style={{ width: `${(rejectedCount / totalTier) * 100}%` }}>Rejected {rejectedCount}</span> : null}
            </div>
          ) : (
            <div className="heatmapEmpty">No tier distribution yet. Start or complete a run to populate this.</div>
          )}
          <ProgressBar value={Math.min(100, ((yieldReport.data?.export_ready_records || readyCount) / Math.max(1, latest.target_verified_leads || 10)) * 100)} label="Progress toward target" />
        </Card>
        <Card className="dashboardSideCard">
          <h2>Last Run</h2>
          <dl className="definitionGrid">
            <dt>Run</dt><dd>{latest.run_id || "None"}</dd>
            <dt>Status</dt><dd>{latest.status || "Idle"}</dd>
            <dt>Market</dt><dd>{[latest.country, latest.city].filter(Boolean).join(" / ") || "Not selected"}</dd>
            <dt>Brave Today</dt><dd>{brave.data?.requests_used_today ?? 0} requests - ${Number(brave.data?.estimated_cost_today || 0).toFixed(2)}</dd>
          </dl>
          <div className="actions">
            <Button variant="primary" onClick={() => setPage("Find Leads")}>Start New Lead Run</Button>
            <Button onClick={() => setPage("Runs")}>View Yield Report</Button>
          </div>
        </Card>
      </div>

      <Card className="activityCard">
        <div className="sectionLine">
          <div>
            <h2>Recent Activity</h2>
            <p className="muted">Latest review work from the active run. Manual contact history lives in Pipeline.</p>
          </div>
          <BarChart3 size={20} />
        </div>
        {recentRows.length ? (
          <DataTable rows={recentRows} columns={["Event", "Company", "Detail"]} compact />
        ) : (
          <EmptyState
            title="No active-run review activity yet."
            body="Start a run or review saved leads to see useful activity here. Contact history stays in Pipeline."
          />
        )}
      </Card>
    </main>
  );
}
