import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { api } from "./api.js";
import { PAGES } from "./data.js";
import { Sidebar, ToastStack } from "./components/ui.jsx";
import { useAsync } from "./hooks/useAsync.js";
import { useKeyboardShortcuts } from "./hooks/useKeyboardShortcuts.js";
import { useToast } from "./hooks/useToast.js";
import { Dashboard } from "./pages/Dashboard.jsx";
import { ExportPage } from "./pages/Export.jsx";
import { FindLeads } from "./pages/FindLeads.jsx";
import { HealthReportPage } from "./pages/HealthReport.jsx";
import { MemoryPage } from "./pages/Memory.jsx";
import { PipelinePage } from "./pages/Pipeline.jsx";
import { ReviewLeads } from "./pages/Review.jsx";
import { RunsPage } from "./pages/Runs.jsx";
import { SettingsPage } from "./pages/Settings.jsx";
import "./styles.css";

function App() {
  const [page, setPage] = useState("Dashboard");
  const [currentRunIdValue, setCurrentRunIdValue] = useState(() => {
    const saved = window.localStorage.getItem("current_run_id");
    const parsed = Number(saved);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  });
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [shortcutsEnabled, setShortcutsEnabled] = useState(false);
  const [reviewFilter, setReviewFilter] = useState("all");
  const [keyboardAction, setKeyboardAction] = useState("");
  const health = useAsync(api.health, []);
  const runs = useAsync(api.runs, []);
  const { toasts, pushToast, removeToast } = useToast();
  const shortcuts = useKeyboardShortcuts({
    enabled: shortcutsEnabled,
    setPage,
    onReviewAction: (action) => setKeyboardAction(action),
  });

  function setCurrentRunId(runId) {
    const parsed = Number(runId);
    if (Number.isFinite(parsed) && parsed > 0) {
      window.localStorage.setItem("current_run_id", String(parsed));
      setCurrentRunIdValue(parsed);
    } else {
      window.localStorage.removeItem("current_run_id");
      setCurrentRunIdValue(null);
    }
  }

  useEffect(() => {
    const latestRunId = Number(runs.data?.latest_run?.run_id);
    if (Number.isFinite(latestRunId) && latestRunId > 0 && latestRunId !== currentRunIdValue) {
      setCurrentRunId(latestRunId);
    }
  }, [runs.data?.latest_run?.run_id]);

  const currentRunId = currentRunIdValue;
  const body = useMemo(() => {
    if (page === "Dashboard") return <Dashboard currentRunId={currentRunId} setPage={setPage} setReviewFilter={setReviewFilter} />;
    if (page === "Find Leads") return <FindLeads currentRunId={currentRunId} setCurrentRunId={setCurrentRunId} setPage={setPage} pushToast={pushToast} />;
    if (page === "Review Leads") {
      return (
        <ReviewLeads
          currentRunId={currentRunId}
          initialFilter={reviewFilter}
          pushToast={pushToast}
          keyboardAction={keyboardAction}
          clearKeyboardAction={() => setKeyboardAction("")}
        />
      );
    }
    if (page === "Pipeline") return <PipelinePage pushToast={pushToast} />;
    if (page === "Export") return <ExportPage currentRunId={currentRunId} pushToast={pushToast} />;
    if (page === "Runs") return <RunsPage currentRunId={currentRunId} />;
    if (page === "Memory") return <MemoryPage />;
    if (page === "Health Report") return <HealthReportPage currentRunId={currentRunId} pushToast={pushToast} />;
    return (
      <SettingsPage
        setPage={setPage}
        shortcutsEnabled={shortcutsEnabled}
        setShortcutsEnabled={setShortcutsEnabled}
        showHelp={shortcuts.showHelp}
        setShowHelp={shortcuts.setShowHelp}
      />
    );
  }, [currentRunId, keyboardAction, page, pushToast, reviewFilter, shortcuts.setShowHelp, shortcuts.showHelp, shortcutsEnabled]);

  return (
    <div className={`shell ${sidebarCollapsed ? "navCollapsed" : ""}`}>
      <Sidebar
        pages={PAGES}
        page={page}
        setPage={setPage}
        collapsed={sidebarCollapsed}
        setCollapsed={setSidebarCollapsed}
        backendOk={health.data?.status === "ok"}
      />
      {body}
      <ToastStack toasts={toasts} onDismiss={removeToast} />
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
