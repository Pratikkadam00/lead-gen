import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Archive,
  BarChart3,
  Brain,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Download,
  Gauge,
  HeartPulse,
  Home,
  Loader2,
  Pause,
  Phone,
  Play,
  RefreshCw,
  Search,
  Settings,
  Square,
  X,
} from "lucide-react";
import { SAFE_COLUMNS } from "../data.js";

export const Icons = {
  Archive,
  BarChart3,
  Brain,
  CheckCircle2,
  ClipboardList,
  Download,
  Gauge,
  Home,
  Pause,
  Phone,
  Play,
  RefreshCw,
  Search,
  Settings,
  Square,
};

export function Button({
  children,
  variant = "secondary",
  loading = false,
  disabled = false,
  disabledReason = "",
  className = "",
  icon: Icon,
  ...props
}) {
  const isDisabled = disabled || loading;
  return (
    <button
      type="button"
      className={`btn ${variant} ${className}`.trim()}
      disabled={isDisabled}
      title={isDisabled && disabledReason ? disabledReason : props.title}
      {...props}
    >
      {loading ? <Loader2 className="btnIcon spinIcon" size={16} /> : Icon ? <Icon className="btnIcon" size={16} /> : null}
      <span>{loading ? "Working..." : children}</span>
    </button>
  );
}

export function Card({ children, className = "", interactive = false, onClick }) {
  return (
    <section className={`card ${interactive ? "interactive" : ""} ${className}`.trim()} onClick={onClick}>
      {children}
    </section>
  );
}

export function KpiCard({ title, value, subtitle, tone = "info", onClick, icon: Icon }) {
  return (
    <button type="button" className={`kpiCard tone-${tone}`} onClick={onClick} disabled={!onClick} title={onClick ? "" : "Informational metric"}>
      <span className="kpiTop">
        <span className={`statusDot ${tone}`} />
        {Icon ? <Icon size={18} /> : null}
      </span>
      <span className="kpiTitle">{title}</span>
      <strong>{value ?? "0"}</strong>
      {subtitle ? <small>{subtitle}</small> : null}
    </button>
  );
}

export function StatusBadge({ children, tone = "info" }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

export function TierBadge({ value }) {
  const text = String(value || "Needs Review");
  const tone = text.toLowerCase().includes("tier 1") ? "tier1" : text.toLowerCase().includes("tier 2") ? "tier2" : "info";
  return <StatusBadge tone={tone}>{text}</StatusBadge>;
}

export function LeadUsefulnessBadge({ value }) {
  const label = String(value || "Review before contact");
  const lower = label.toLowerCase();
  const tone = lower.includes("ready") ? "success" : lower.includes("do not") ? "danger" : lower.includes("later") ? "info" : "warning";
  return <StatusBadge tone={tone}>{label}</StatusBadge>;
}

export function PageHeader({ title, subtitle, children }) {
  return (
    <header className="pageHeader">
      <div>
        <h1>{title}</h1>
        {subtitle ? <p>{subtitle}</p> : null}
      </div>
      <div className="headerActions">{children}</div>
    </header>
  );
}

export function SectionHeader({ title, subtitle, children }) {
  return (
    <div className="sectionLine">
      <div>
        <h2>{title}</h2>
        {subtitle ? <p className="muted">{subtitle}</p> : null}
      </div>
      <div className="actions inlineActions">{children}</div>
    </div>
  );
}

export function EmptyState({ title = "No records to show.", body = "", action }) {
  return (
    <div className="emptyState">
      <div className="emptyIcon">◇</div>
      <strong>{title}</strong>
      {body ? <p>{body}</p> : null}
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  if (!error) return null;
  return (
    <div className="notice danger">
      <strong>Something needs attention.</strong>
      <p>{error}</p>
      {onRetry ? <Button variant="danger" onClick={onRetry}>Retry</Button> : null}
    </div>
  );
}

export function Skeleton({ rows = 3 }) {
  return (
    <div className="skeletonStack" aria-label="Loading content">
      {Array.from({ length: rows }).map((_, index) => <span className="skeletonLine" key={index} />)}
    </div>
  );
}

export function ToastStack({ toasts, onDismiss }) {
  return (
    <div className="toastStack" aria-live="polite">
      {toasts.map((toast) => (
        <button type="button" className={`toast ${toast.tone}`} key={toast.id} onClick={() => onDismiss(toast.id)}>
          {toast.message}
        </button>
      ))}
    </div>
  );
}

function badgeCell(column, value) {
  const label = String(value || "");
  const lower = label.toLowerCase();
  if (column === "Email Status") {
    const tone = lower.includes("deliverable") ? "success" : lower.includes("risky") ? "warning" : lower.includes("bad") ? "danger" : "info";
    return <StatusBadge tone={tone}>{label || "Not Checked"}</StatusBadge>;
  }
  if (column === "Lead Usefulness") return <LeadUsefulnessBadge value={label} />;
  if (column === "Priority" && label && label !== "Standard") {
    const tone = lower.includes("meta") ? "meta" : lower.includes("hot") ? "hot" : "warning";
    return <StatusBadge tone={tone}>{label}</StatusBadge>;
  }
  if (column.includes("Status") || column === "Target Match" || column === "Contact Status") {
    const tone = lower.includes("approved") || lower.includes("ready") || lower.includes("exact") || lower.includes("replied") ? "success"
      : lower.includes("reject") || lower.includes("do not") || lower.includes("dead") ? "danger"
        : lower.includes("review") || lower.includes("contacted") ? "warning"
          : "info";
    return <StatusBadge tone={tone}>{label || "Unknown"}</StatusBadge>;
  }
  if (column === "Website" && label.startsWith("http")) {
    return <a href={label} target="_blank" rel="noreferrer">{label}</a>;
  }
  return label;
}

export function DataTable({ rows = [], columns = SAFE_COLUMNS, compact = false, onRowClick, selectedRowId }) {
  const [sortKey, setSortKey] = useState("");
  const [sortDir, setSortDir] = useState("asc");
  const sortedRows = useMemo(() => {
    if (!sortKey) return rows;
    return [...rows].sort((a, b) => {
      const left = String(a[sortKey] ?? "").toLowerCase();
      const right = String(b[sortKey] ?? "").toLowerCase();
      const order = left.localeCompare(right, undefined, { numeric: true });
      return sortDir === "asc" ? order : -order;
    });
  }, [rows, sortDir, sortKey]);
  if (!rows.length) return <EmptyState />;
  return (
    <div className={`tableWrap ${compact ? "compact" : ""}`}>
      <table>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} style={{ resize: "horizontal", overflow: "auto" }}>
                <button
                  type="button"
                  className="tableSort"
                  onClick={() => {
                    setSortDir(sortKey === column && sortDir === "asc" ? "desc" : "asc");
                    setSortKey(column);
                  }}
                >
                  {column}{sortKey === column ? (sortDir === "asc" ? " ↑" : " ↓") : ""}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sortedRows.map((row, index) => {
            const rowId = row["Lead ID"] || row.Company || index;
            return (
              <tr
                key={`${rowId}-${index}`}
                className={`${onRowClick ? "clickableRow" : ""} ${selectedRowId === row["Lead ID"] ? "selected" : ""}`.trim()}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
              >
                {columns.map((column) => <td key={column}>{badgeCell(column, row[column])}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Modal({ open, title, children, onClose }) {
  const modalRef = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const previousActive = document.activeElement;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") onClose?.();
    };
    window.addEventListener("keydown", closeOnEscape);
    window.setTimeout(() => {
      const firstButton = modalRef.current?.querySelector("button");
      firstButton?.focus();
    }, 0);
    return () => {
      window.removeEventListener("keydown", closeOnEscape);
      previousActive?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="modalBackdrop" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="modalCard" ref={modalRef} onClick={(event) => event.stopPropagation()}>
        <div className="sectionLine">
          <h2>{title}</h2>
          <Button variant="ghost" onClick={onClose} icon={X}>Close</Button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function ProgressBar({ value = 0, label = "" }) {
  const safeValue = Math.max(0, Math.min(100, Number(value) || 0));
  return (
    <div className="progressBlock">
      <div className="sectionLine tight">
        <small>{label}</small>
        <small>{safeValue.toFixed(0)}%</small>
      </div>
      <div className="progressTrack">
        <span style={{ width: `${safeValue}%` }} />
      </div>
    </div>
  );
}

export function Sidebar({ pages, page, setPage, collapsed, setCollapsed, backendOk }) {
  const iconMap = {
    Dashboard: Home,
    "Find Leads": Search,
    "Review Leads": ClipboardList,
    Pipeline: Phone,
    Export: Download,
    Runs: BarChart3,
      Memory: Brain,
      Settings,
      "Health Report": HeartPulse,
    };
  return (
    <aside className={collapsed ? "collapsed" : ""}>
      <div className="brandRow">
        <div className="brandMark">SR</div>
        {!collapsed ? (
          <div>
            <h2>Sales Research</h2>
            <p>Operator dashboard</p>
          </div>
        ) : null}
        <Button variant="ghost" className="collapseBtn" onClick={() => setCollapsed(!collapsed)} icon={collapsed ? ChevronRight : ChevronLeft}>
          {!collapsed ? "Collapse" : "Open"}
        </Button>
      </div>
      <nav>
        {pages.map((item) => {
          const Icon = iconMap[item] || Gauge;
          return (
            <Button className={item === page ? "active navBtn" : "navBtn"} variant="ghost" key={item} onClick={() => setPage(item)} icon={Icon}>
              {!collapsed ? item : ""}
            </Button>
          );
        })}
      </nav>
      <div className="sideNote">
        <span className={`backendDot ${backendOk ? "ready" : "down"}`} />
        {!collapsed ? <span>{backendOk ? "Backend online" : "Backend offline"} - No outreach is sent by this app.</span> : null}
      </div>
    </aside>
  );
}

export function SourceToggle({ checked, onChange, title, body, icon: Icon }) {
  return (
    <label className={`sourceCard ${checked ? "selected" : ""}`}>
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span className="sourceIcon">{Icon ? <Icon size={20} /> : null}</span>
      <strong>{title}</strong>
      <small>{body}</small>
    </label>
  );
}

export function CopyButton({ text, pushToast }) {
  return (
    <Button
      variant="ghost"
      onClick={() => {
        navigator.clipboard?.writeText(text || "");
        pushToast?.("Copied", "success");
      }}
      disabled={!text}
      disabledReason="Nothing to copy"
    >
      Copy
    </Button>
  );
}
