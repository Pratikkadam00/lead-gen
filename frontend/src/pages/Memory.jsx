import React from "react";
import { api } from "../api.js";
import { useAsync } from "../hooks/useAsync.js";
import { Card, DataTable, ErrorState, KpiCard, PageHeader, SectionHeader } from "../components/ui.jsx";

export function MemoryPage() {
  const memory = useAsync(() => api.memory({}), []);
  const domains = (memory.data?.researched_domains || []).map((row) => ({
    Domain: row.domain,
    Source: row.source_type || "search",
    Run: row.last_seen_run_id || "",
    Status: row.last_status || "",
    "Rejection Reason": row.rejection_reason || "",
    "Cooldown Type": row.cooldown_type || "",
    "Lead ID": row.lead_id || "",
    Cooldown: row.cooldown_until || "",
    Notes: row.notes || row.cooldown_reason || "",
    "Last Checked": row.last_visited_at || "",
  }));
  return (
    <main>
      <PageHeader title="Memory" subtitle="See researched domains, exports, skipped records, and duplicate merges." />
      <ErrorState error={memory.error} />
      <div className="grid four">
        <KpiCard title="Researched Domains" value={memory.data?.researched_domains?.length ?? 0} />
        <KpiCard title="Search History" value={memory.data?.search_task_history?.length ?? 0} />
        <KpiCard title="Exports" value={memory.data?.export_history?.length ?? 0} />
        <KpiCard title="Skipped Records" value={memory.data?.skipped_records?.length ?? 0} />
      </div>
      <Card>
        <SectionHeader title="Researched Domains" subtitle="Cooldown saves budget but existing saved records remain visible." />
        <DataTable columns={["Domain", "Source", "Run", "Status", "Rejection Reason", "Cooldown Type", "Lead ID", "Cooldown", "Notes", "Last Checked"]} rows={domains} compact />
      </Card>
    </main>
  );
}
