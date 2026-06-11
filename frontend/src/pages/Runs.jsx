import React from "react";
import { api } from "../api.js";
import { useAsync } from "../hooks/useAsync.js";
import { Card, DataTable, ErrorState, KpiCard, PageHeader, SectionHeader } from "../components/ui.jsx";

export function RunsPage({ currentRunId }) {
  const runs = useAsync(api.runs, []);
  const yieldReport = useAsync(() => currentRunId ? api.runYield(currentRunId) : Promise.resolve(null), [currentRunId]);
  const rejectionRows = Object.entries(yieldReport.data?.rejection_breakdown || {}).map(([reason, count]) => ({
    Reason: reason,
    Count: count,
  }));
  const runRows = (runs.data?.runs || []).map((run) => ({
    Run: run.run_id,
    Name: run.run_name,
    Market: [run.country, run.city].filter(Boolean).join(" / "),
    Target: run.target_type,
    Status: run.status,
    Started: run.started_at,
    Completed: run.completed_at || "",
  }));
  return (
    <main>
      <PageHeader title="Runs" subtitle="Monitor saved research runs and yield reports." />
      <ErrorState error={runs.error || yieldReport.error} />
      <Card>
        <SectionHeader title="Recent Runs" subtitle="Bounded sessions with saved checkpoints." />
        <DataTable rows={runRows} columns={["Run", "Name", "Market", "Target", "Status", "Started", "Completed"]} compact />
      </Card>
      {yieldReport.data ? (
        <Card>
          <SectionHeader title="Run Yield Report" subtitle={yieldReport.data.recommended_next_action} />
          <div className="grid four">
            <KpiCard title="Tasks completed" value={yieldReport.data.tasks_completed} />
            <KpiCard title="Export ready" value={yieldReport.data.export_ready_records} tone="success" />
            <KpiCard title="Reactivated Hot" value={yieldReport.data.reactivated_hot_count || 0} tone="hot" />
            <KpiCard title="Duplicates" value={yieldReport.data.duplicates_skipped} tone="warning" />
          </div>
          {rejectionRows.length ? <><h3>Rejection Breakdown</h3><DataTable columns={["Reason", "Count"]} rows={rejectionRows} compact /></> : null}
        </Card>
      ) : null}
    </main>
  );
}
