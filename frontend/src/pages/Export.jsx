import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Bug, CheckCircle2, Download, FileSpreadsheet, FileText, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../api.js";
import { EXPORT_SCOPES } from "../data.js";
import { Button, Card, ErrorState, KpiCard, PageHeader, SectionHeader, StatusBadge } from "../components/ui.jsx";

const SCOPE_HELP = {
  current_run_only: "Best default. Exports only qualified records created, reused, or updated in the selected run.",
  never_exported_only: "Use for a fresh prospecting batch across memory. Already exported records stay out.",
  updated_since_last_export: "Use when old records improved after a later run and should be contacted again.",
  selected_leads_only: "Exports manually selected rows. Disabled here until selected rows are passed from Review.",
  all_approved_reexport: "Re-exports old approved records. Use only when you intentionally want duplicates across files.",
};

const EXPORT_TYPES = {
  sales_action_csv: {
    label: "Sales Action CSV",
    body: "Clean call list for manual outreach.",
    icon: FileSpreadsheet,
    primary: true,
  },
  sales_action_docx: {
    label: "Sales Action DOCX",
    body: "Human-readable brief for review or sharing.",
    icon: FileText,
  },
  internal_research_csv: {
    label: "Internal Debug CSV",
    body: "Technical audit trail. Not for outreach.",
    icon: Bug,
    advanced: true,
  },
};

function formatReason(reason) {
  return String(reason || "not exportable")
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function OptionCard({ active, disabled = false, icon: Icon, title, body, meta, onClick }) {
  return (
    <button
      type="button"
      className={`optionCard ${active ? "selected" : ""}`.trim()}
      disabled={disabled}
      title={disabled ? body : ""}
      onClick={onClick}
    >
      <span className="optionIcon">{Icon ? <Icon size={20} /> : null}</span>
      <strong>{title}</strong>
      <small>{body}</small>
      {meta ? <em>{meta}</em> : null}
    </button>
  );
}

export function ExportPage({ currentRunId, pushToast }) {
  const [scope, setScope] = useState("current_run_only");
  const [exportType, setExportType] = useState("sales_action_csv");
  const [preview, setPreview] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [onlyNotContacted, setOnlyNotContacted] = useState(true);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState("");

  const previewSummary = preview?.preview || {};
  const skippedReasons = preview?.skipped_reasons || {};
  const selectedCount = Number(preview?.selected_count || 0);
  const skippedCount = Number(preview?.skipped_count || 0);
  const candidateCount = Number(preview?.candidate_count || 0);
  const selectedRunMissing = scope === "current_run_only" && !currentRunId;
  const selectedRecordsUnavailable = scope === "selected_leads_only";
  const canExport = selectedCount > 0 && !selectedRunMissing && !selectedRecordsUnavailable;
  const oldRecordsIncluded = scope === "current_run_only" ? "No" : "Depends";
  const alreadyExportedIncluded = scope === "all_approved_reexport" ? "Yes" : "No";

  const skipRows = useMemo(() => (
    Object.entries(skippedReasons)
      .sort((left, right) => Number(right[1]) - Number(left[1]))
      .slice(0, 8)
  ), [skippedReasons]);

  function previewPayload(nextScope = scope, nextType = exportType, nextOnlyNotContacted = onlyNotContacted) {
    return {
      export_type: nextType,
      export_scope: nextScope,
      selected_run_id: currentRunId,
      selected_lead_ids: null,
      allow_reexport: nextScope === "all_approved_reexport",
      only_not_contacted: nextOnlyNotContacted,
    };
  }

  async function loadPreview(nextScope = scope, nextType = exportType, nextOnlyNotContacted = onlyNotContacted) {
    if (nextScope === "current_run_only" && !currentRunId) {
      setPreview({ selected_count: 0, selected_lead_ids: [], skipped_count: 0, candidate_count: 0, skipped_reasons: {}, preview: { total_records_selected: 0 } });
      setError("");
      return;
    }
    setLoading(true);
    try {
      const payload = await api.exportPreview(previewPayload(nextScope, nextType, nextOnlyNotContacted));
      setPreview(payload);
      setError("");
    } catch (err) {
      setError(err.message || String(err));
      pushToast?.(err.message || String(err), "danger");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let alive = true;
    async function refreshPreview() {
      try {
        if (scope === "current_run_only" && !currentRunId) {
          if (!alive) return;
          setPreview({ selected_count: 0, selected_lead_ids: [], skipped_count: 0, candidate_count: 0, skipped_reasons: {}, preview: { total_records_selected: 0 } });
          setError("");
          return;
        }
        const payload = await api.exportPreview(previewPayload(scope, exportType, onlyNotContacted));
        if (!alive) return;
        setPreview(payload);
        setError("");
      } catch (err) {
        if (alive) setError(err.message || String(err));
      }
    }
    refreshPreview();
    const timer = window.setInterval(refreshPreview, 8000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [currentRunId, scope, exportType, onlyNotContacted]);

  async function generate(type = exportType) {
    if (scope === "current_run_only" && !currentRunId) {
      setError("Select or start a run before exporting this run only.");
      return;
    }
    if (scope === "selected_leads_only") {
      setError("Selected-record export needs selected rows from Review. Choose another export option for now.");
      return;
    }
    setGenerating(type);
    setError("");
    try {
      const result = await api.generateExport(previewPayload(scope, type, onlyNotContacted));
      setMessage(`Created ${EXPORT_TYPES[type]?.label || "export"}: ${result.path}`);
      pushToast?.(`${EXPORT_TYPES[type]?.label || "Export"} created`, "success");
      await loadPreview(scope, type, onlyNotContacted);
    } catch (err) {
      setError(err.message || String(err));
      pushToast?.(err.message || String(err), "danger");
    } finally {
      setGenerating("");
    }
  }

  return (
    <main>
      <PageHeader title="Export" subtitle="Build a clean manual-outreach file. Sales Action exports hide rejected, duplicate, contacted, bad-contact, and old unchanged rows by default.">
        <StatusBadge tone="success">Fresh-only default</StatusBadge>
        <StatusBadge tone="info">Manual outreach only</StatusBadge>
      </PageHeader>
      <ErrorState error={error} onRetry={() => loadPreview()} />

      <Card className="exportHero">
        <SectionHeader title="1. Choose export file" subtitle="Use Sales Action CSV for your actual outreach list. Keep debug exports separate.">
          <Button icon={RefreshCw} loading={loading} onClick={() => loadPreview()}>Refresh Preview</Button>
        </SectionHeader>
        <div className="exportTypeGrid">
          {Object.entries(EXPORT_TYPES).map(([value, config]) => (
            <OptionCard
              key={value}
              active={exportType === value}
              icon={config.icon}
              title={config.label}
              body={config.body}
              meta={config.advanced ? "Advanced" : config.primary ? "Recommended" : ""}
              onClick={() => {
                setExportType(value);
                loadPreview(scope, value).catch((err) => setError(err.message || String(err)));
              }}
            />
          ))}
        </div>
      </Card>

      <div className="exportLayout">
        <Card>
          <SectionHeader title="2. Choose records" subtitle={EXPORT_SCOPES[scope]} />
          <div className="scopeGrid">
            {Object.entries(EXPORT_SCOPES).map(([value, label]) => (
              <OptionCard
                key={value}
                active={scope === value}
                disabled={value === "selected_leads_only"}
                icon={value === "all_approved_reexport" ? AlertTriangle : ShieldCheck}
                title={label}
                body={SCOPE_HELP[value]}
                meta={value === "current_run_only" ? "Default" : value === "all_approved_reexport" ? "Use carefully" : ""}
                onClick={() => {
                  if (value === "selected_leads_only") return;
                  setScope(value);
                  loadPreview(value, exportType).catch((err) => setError(err.message || String(err)));
                }}
              />
            ))}
          </div>

          <label className="togglePanel">
            <input
              type="checkbox"
              checked={onlyNotContacted}
              onChange={(event) => {
                const checked = event.target.checked;
                setOnlyNotContacted(checked);
                loadPreview(scope, exportType, checked).catch((err) => setError(err.message || String(err)));
              }}
            />
            <span>
              <strong>Only export Not Contacted leads</strong>
              <small>Recommended. Prevents duplicate outreach to leads already logged in Pipeline.</small>
            </span>
          </label>

          <div className="notice">
            Selected export option: {EXPORT_SCOPES[scope]}. Old unchanged records excluded.
            {scope === "all_approved_reexport" ? " This option can intentionally repeat old records." : ""}
          </div>
          {!currentRunId && scope === "current_run_only" ? <div className="notice">Start a run first, or intentionally choose another export option.</div> : null}
          {scope === "selected_leads_only" ? <div className="notice danger">Selected-record export is disabled here because no selected row IDs were passed from Review.</div> : null}
        </Card>

        <Card className="previewPanel">
          <SectionHeader title="3. Preview before export" subtitle="No file is created until you click an export button." />
          <div className="grid four">
            <KpiCard title="Selected Run" value={currentRunId || "None"} />
            <KpiCard title="Records to export" value={selectedCount} tone={selectedCount ? "success" : "warning"} />
            <KpiCard title="Records checked" value={candidateCount} />
            <KpiCard title="Records skipped" value={skippedCount} tone={skippedCount ? "warning" : "success"} />
            <KpiCard title="Deliverable Emails" value={previewSummary.deliverable_email_records ?? 0} />
            <KpiCard title="Already Contacted Skipped" value={previewSummary.already_contacted_records_skipped ?? 0} tone="warning" />
            <KpiCard title="Old records included" value={oldRecordsIncluded} />
            <KpiCard title="Already exported included" value={alreadyExportedIncluded} />
          </div>

          <div className="policyList">
            <span><CheckCircle2 size={16} />Rejected, archived, duplicate, and do-not-export rows stay out.</span>
            <span><CheckCircle2 size={16} />Bad emails and malformed contact values stay out of Sales Action exports.</span>
            <span><CheckCircle2 size={16} />Debug fields stay in internal exports, not the sales file.</span>
          </div>

          {skipRows.length ? (
            <div className="skipList">
              <h3>Why records were skipped</h3>
              {skipRows.map(([reason, count]) => (
                <div key={reason}>
                  <span>{formatReason(reason)}</span>
                  <strong>{count}</strong>
                </div>
              ))}
            </div>
          ) : (
            <div className="notice success">No skip reasons reported for this preview.</div>
          )}

          <div className="exportButtons">
            <Button
              variant="primary"
              icon={Download}
              loading={generating === "sales_action_csv"}
              disabled={!canExport}
              disabledReason={selectedRunMissing ? "Start or select a run first" : selectedRecordsUnavailable ? "Selected row IDs are not available here" : "No records selected for export"}
              onClick={() => generate("sales_action_csv")}
            >
              Export Sales Action CSV
            </Button>
            <Button
              icon={FileText}
              loading={generating === "sales_action_docx"}
              disabled={!canExport}
              disabledReason={selectedRunMissing ? "Start or select a run first" : selectedRecordsUnavailable ? "Selected row IDs are not available here" : "No records selected for export"}
              onClick={() => generate("sales_action_docx")}
            >
              Export DOCX Brief
            </Button>
            <Button
              icon={Bug}
              loading={generating === "internal_research_csv"}
              disabled={!currentRunId && scope === "current_run_only"}
              disabledReason="Start or select a run first"
              onClick={() => generate("internal_research_csv")}
            >
              Export Internal Debug CSV
            </Button>
          </div>

          {message ? <div className="notice success">{message}</div> : null}
        </Card>
      </div>
    </main>
  );
}
