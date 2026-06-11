import React from "react";
import { api } from "../api.js";
import { useAsync } from "../hooks/useAsync.js";
import { Button, Card, ErrorState, KpiCard, Modal, PageHeader, SectionHeader, StatusBadge } from "../components/ui.jsx";

export function SettingsPage({ setPage, shortcutsEnabled, setShortcutsEnabled, showHelp, setShowHelp }) {
  const system = useAsync(api.systemCheck, []);
  const brave = useAsync(() => api.braveStatus(), []);
  return (
    <main>
      <PageHeader title="Settings" subtitle="Local dashboard settings and provider budgets. The actual API key is never shown.">
        <StatusBadge tone={system.data?.status === "Ready" ? "success" : "warning"}>{system.data?.status || "Checking"}</StatusBadge>
      </PageHeader>
      <ErrorState error={system.error || brave.error} />
      <div className="grid four">
        <KpiCard title="System" value={system.data?.status || "Checking"} />
        <KpiCard title="Brave" value={brave.data?.brave_enabled ? "On" : "Off"} />
        <KpiCard title="Used today" value={brave.data?.requests_used_today ?? 0} />
        <KpiCard title="Monthly budget" value={`$${Number(brave.data?.monthly_budget_usd || 0).toFixed(2)}`} />
      </div>
      <Card>
        <SectionHeader title="Operator Preferences" subtitle="Dark theme is always on for this dashboard." />
        <label className="checkLine">
          <input type="checkbox" checked={shortcutsEnabled} onChange={(event) => setShortcutsEnabled(event.target.checked)} />
          Enable keyboard shortcuts
        </label>
        <Button onClick={() => setShowHelp(true)} disabled={!shortcutsEnabled} disabledReason="Enable keyboard shortcuts first">Show shortcut help</Button>
      </Card>
      <Card>
        <SectionHeader title="Health Report" subtitle="Open a read-only integrity report for backend health, lead coverage, discovery performance, and recent errors." />
        <Button variant="primary" onClick={() => setPage?.("Health Report")}>Open Health Report</Button>
      </Card>
      <Card>
        <h2>Safety</h2>
        <p className="muted">Only public or user-provided business records are used. All outreach messages are drafts for manual review. This dashboard does not show or print the search API key.</p>
      </Card>
      <Modal open={showHelp} title="Keyboard Shortcuts" onClose={() => setShowHelp(false)}>
        <div className="shortcutGrid">
          <span>?</span><p>Open this help</p>
          <span>g d</span><p>Dashboard</p>
          <span>g f</span><p>Find Leads</p>
          <span>g r</span><p>Review</p>
          <span>g p</span><p>Pipeline</p>
          <span>A / R / S</span><p>Approve, reject, or save current review lead</p>
          <span>J / K</span><p>Move next or previous lead</p>
        </div>
      </Modal>
    </main>
  );
}
