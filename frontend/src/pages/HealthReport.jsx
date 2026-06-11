import React, { useMemo } from "react";
import { Activity, Database, MailCheck, RefreshCw, ShieldCheck, UsersRound } from "lucide-react";
import { api } from "../api.js";
import { useAsync } from "../hooks/useAsync.js";
import { Button, Card, DataTable, EmptyState, ErrorState, KpiCard, PageHeader, SectionHeader, StatusBadge } from "../components/ui.jsx";

function statusTone(status) {
  if (status === "Ready") return "success";
  if (status === "Needs attention") return "warning";
  if (status === "Failed") return "danger";
  return "info";
}

function asRows(items, fallbackLabel = "No records yet") {
  if (!items || !items.length) return [];
  return items;
}

const STATUS_COLUMNS = ["Status", "Count"];
const CHANNEL_COLUMNS = ["Channel", "Total Records", "Useful Records", "Rejected Records", "Success Rate"];
const ERROR_COLUMNS = ["Time", "Type", "Source", "Message"];

export function HealthReportPage({ currentRunId, pushToast }) {
  const [refreshKey, setRefreshKey] = React.useState(0);
  const report = useAsync(() => api.fullHealthReport(currentRunId), [currentRunId, refreshKey]);
  const data = report.data || {};
  const leadStatusRows = useMemo(() => asRows(data.lead_status_counts).map((row) => ({
    Status: row.status || "Unknown",
    Count: row.count ?? 0,
  })), [data.lead_status_counts]);
  const channelRows = useMemo(() => asRows(data.discovery_channel_performance).map((row) => ({
    Channel: row.channel || "Unknown",
    "Total Records": row.total_records ?? 0,
    "Useful Records": row.useful_records ?? 0,
    "Rejected Records": row.rejected_records ?? 0,
    "Success Rate": `${row.success_rate_percent ?? 0}%`,
  })), [data.discovery_channel_performance]);
  const errorRows = useMemo(() => asRows(data.recent_errors).map((row) => ({
    Time: row.created_at || "",
    Type: row.event_type || "Unknown",
    Source: row.source || "Unknown",
    Message: row.message || "",
  })), [data.recent_errors]);
  const email = data.email_verification || {};
  const dm = data.decision_maker_coverage || {};
  const brave = data.brave_usage || {};
  const db = data.database || {};

  function refresh() {
    setRefreshKey((value) => value + 1);
    pushToast?.("Health report refreshed", "success");
  }

  return (
    <main>
      <PageHeader title="Health Report" subtitle="Read-only operating health for the local backend, database, discovery spend, and lead quality coverage.">
        <StatusBadge tone={statusTone(data.status)}>{data.status || "Checking"}</StatusBadge>
      </PageHeader>
      <ErrorState error={report.error} onRetry={refresh} />

      <div className="grid four">
        <KpiCard title="Backend API" value={data.backend?.status || "Checking"} icon={ShieldCheck} tone={data.backend?.status === "ok" ? "success" : "danger"} />
        <KpiCard title="Brave Month" value={`${brave.requests_this_month ?? 0} req`} subtitle={`$${Number(brave.cost_this_month || 0).toFixed(2)} used`} icon={Activity} />
        <KpiCard title="Total Leads" value={data.total_leads ?? 0} icon={UsersRound} />
        <KpiCard title="Database Size" value={`${Number(db.size_mb || 0).toFixed(2)} MB`} icon={Database} />
      </div>

      <div className="grid four">
        <KpiCard title="Deliverable Emails" value={`${email.deliverable ?? 0}`} subtitle={`${email.deliverable_percent ?? 0}% of emails found`} icon={MailCheck} tone="success" />
        <KpiCard title="Email Unknown" value={`${email.unknown ?? 0}`} subtitle={`${email.unknown_percent ?? 0}% unknown`} tone="warning" />
        <KpiCard title="Tier 1 With Decision Maker" value={dm.tier_1_with_decision_maker ?? 0} subtitle={`${dm.coverage_percent ?? 0}% coverage`} />
        <KpiCard title="Recent Errors" value={(data.recent_errors || []).length} tone={(data.recent_errors || []).length ? "warning" : "success"} />
      </div>

      <Card>
        <SectionHeader title="Brave Usage" subtitle="Budget visibility only. The API key is never displayed.">
          <Button icon={RefreshCw} loading={report.loading} onClick={refresh}>Refresh Health Report</Button>
        </SectionHeader>
        <dl className="definitionGrid">
          <dt>Enabled</dt><dd>{brave.enabled ? "Yes" : "No"}</dd>
          <dt>Today</dt><dd>{brave.requests_today ?? 0} requests - ${Number(brave.cost_today || 0).toFixed(2)}</dd>
          <dt>This month</dt><dd>{brave.requests_this_month ?? 0} requests - ${Number(brave.cost_this_month || 0).toFixed(2)}</dd>
          <dt>Selected run</dt><dd>{brave.requests_in_run ?? 0} requests - ${Number(brave.cost_in_run || 0).toFixed(2)}</dd>
          <dt>Monthly budget</dt><dd>${Number(brave.monthly_budget_usd || 0).toFixed(2)}</dd>
          <dt>Budget message</dt><dd>{brave.monthly_warning || "Budget available."}</dd>
        </dl>
      </Card>

      <div className="dashboardGrid">
        <Card>
          <SectionHeader title="Lead Status Counts" subtitle="Local database records by current workflow status." />
          {leadStatusRows.length ? <DataTable rows={leadStatusRows} columns={STATUS_COLUMNS} compact /> : <EmptyState title="No lead records yet" />}
        </Card>
        <Card>
          <SectionHeader title="Email Verification" subtitle="Deliverability coverage for public business emails." />
          <dl className="definitionGrid">
            <dt>Emails found</dt><dd>{email.emails_found ?? 0}</dd>
            <dt>Deliverable</dt><dd>{email.deliverable ?? 0}</dd>
            <dt>Risky</dt><dd>{email.risky ?? 0}</dd>
            <dt>Bad</dt><dd>{email.bad ?? 0}</dd>
            <dt>Unknown</dt><dd>{email.unknown ?? 0}</dd>
          </dl>
        </Card>
      </div>

      <Card>
        <SectionHeader title="Discovery Channel Performance" subtitle="Success rate based on saved useful records by source channel." />
        {channelRows.length ? <DataTable rows={channelRows} columns={CHANNEL_COLUMNS} compact /> : <EmptyState title="No channel data yet" body="Run discovery first to populate channel performance." />}
      </Card>

      <Card>
        <SectionHeader title="Recent Errors" subtitle="Latest error, failure, or timeout events from activity logs." />
        {errorRows.length ? <DataTable rows={errorRows} columns={ERROR_COLUMNS} compact /> : <EmptyState title="No recent errors found" />}
      </Card>

      <Card>
        <SectionHeader title="Database" subtitle="Local SQLite operating footprint." />
        <dl className="definitionGrid">
          <dt>Path</dt><dd>{db.path || "Unknown"}</dd>
          <dt>Size</dt><dd>{Number(db.size_mb || 0).toFixed(2)} MB</dd>
          <dt>Last backup timestamp</dt><dd>{db.last_backup_at || "No backup detected"}</dd>
          <dt>Selected run</dt><dd>{data.selected_run?.run_id || currentRunId || "Latest run"}</dd>
        </dl>
      </Card>
    </main>
  );
}
