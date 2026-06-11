import React, { useEffect, useMemo, useState } from "react";
import { Archive, CheckCircle2, Copy, Mail, Search, XCircle } from "lucide-react";
import { api } from "../api.js";
import { Button, Card, CopyButton, EmptyState, ErrorState, LeadUsefulnessBadge, PageHeader, SectionHeader, StatusBadge, TierBadge } from "../components/ui.jsx";

function matchesFilters(row, filters) {
  const text = `${row.Company || ""} ${row["Business Type"] || ""}`.toLowerCase();
  if (filters.search && !text.includes(filters.search.toLowerCase())) return false;
  if (filters.reactivated && !String(row.Priority || "").includes("Reactivated Hot")) return false;
  if (filters.metaAds && !String(row["Meta Ads"] || "").includes("Active")) return false;
  if (filters.hasDecisionMaker && !row["Decision Maker Name"]) return false;
  if (filters.emailVerified && !String(row["Email Status"] || "").toLowerCase().includes("deliverable")) return false;
  if (filters.tier && filters.tier !== "all" && !String(row["Lead Usefulness"] || row.Status || "").toLowerCase().includes(filters.tier)) return false;
  return true;
}

export function ReviewLeads({ currentRunId, initialFilter = "all", pushToast, keyboardAction, clearKeyboardAction }) {
  const [queue, setQueue] = useState(null);
  const [error, setError] = useState("");
  const [approvingAll, setApprovingAll] = useState(false);
  const [activeRow, setActiveRow] = useState(null);
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [filters, setFilters] = useState({
    tier: initialFilter,
    search: "",
    reactivated: false,
    metaAds: false,
    hasDecisionMaker: false,
    emailVerified: false,
  });

  async function load() {
    if (!currentRunId) {
      setQueue(null);
      return;
    }
    const payload = await api.reviewQueue(currentRunId);
    setQueue(payload);
    setError("");
  }

  useEffect(() => {
    let alive = true;
    async function refreshQueue() {
      try {
        const payload = currentRunId ? await api.reviewQueue(currentRunId) : null;
        if (!alive) return;
        setQueue(payload);
        setError("");
      } catch (err) {
        if (alive) setError(err.message || String(err));
      }
    }
    refreshQueue();
    const timer = window.setInterval(refreshQueue, 6000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [currentRunId]);

  useEffect(() => {
    setFilters((current) => ({ ...current, tier: initialFilter || "all" }));
  }, [initialFilter]);

  async function action(leadId, nextAction) {
    await api.reviewAction(leadId, nextAction);
    await load();
    setSelectedIds((ids) => {
      const copyIds = new Set(ids);
      copyIds.delete(leadId);
      return copyIds;
    });
    if (activeRow?.["Lead ID"] === leadId && nextAction !== "approve") setActiveRow(null);
    pushToast?.(nextAction === "approve" ? "Approved" : `${nextAction.replaceAll("_", " ")} saved`, "success");
  }

  async function approveDecisionMaker(row) {
    const leadId = row["Lead ID"];
    const name = row["First Other Decision Maker Name"];
    if (!leadId || !name) return;
    await api.approveDecisionMaker(leadId, {
      name,
      title: row["First Other Decision Maker Title"] || "",
      source_url: row["First Other Decision Maker Source"] || "",
      confidence: row["First Other Decision Maker Confidence"] || "high",
    });
    await load();
    pushToast?.("Decision maker approved", "success");
  }

  const needs = queue?.needs_review?.rows || [];
  const approved = queue?.approved_ready_to_export?.rows || [];
  const rejected = queue?.rejected?.rows || [];
  const visibleNeeds = useMemo(() => needs.filter((row) => matchesFilters(row, filters)), [filters, needs]);
  const active = activeRow || visibleNeeds[0] || approved[0] || null;
  const selectedVisible = visibleNeeds.filter((row) => selectedIds.has(row["Lead ID"]));
  const batchEligible = selectedVisible.filter((row) => row["Lead Usefulness"] !== "Do not contact");

  useEffect(() => {
    if (!keyboardAction || !active?.["Lead ID"]) return;
    if (keyboardAction === "approve" || keyboardAction === "reject" || keyboardAction === "save_for_later") {
      action(active["Lead ID"], keyboardAction).catch((err) => setError(err.message || String(err)));
    }
    clearKeyboardAction?.();
  }, [keyboardAction]);

  async function approveAll() {
    if (!batchEligible.length || approvingAll) return;
    setApprovingAll(true);
    try {
      for (const row of batchEligible) {
        await api.reviewAction(row["Lead ID"], "approve");
      }
      await load();
      setSelectedIds(new Set());
      pushToast?.(`Approved ${batchEligible.length} lead${batchEligible.length === 1 ? "" : "s"}`, "success");
    } catch (err) {
      setError(err.message || String(err));
      pushToast?.(err.message || String(err), "danger");
    } finally {
      setApprovingAll(false);
    }
  }

  return (
    <main>
      <PageHeader title="Review Leads" subtitle={currentRunId ? `Current Run ID ${currentRunId}. Only records still needing review stay in this queue.` : "Start or select a run first."}>
        <StatusBadge tone="warning">{needs.length} need review</StatusBadge>
      </PageHeader>
      <ErrorState error={error} onRetry={() => load().catch((err) => setError(err.message))} />
      {approvingAll ? <div className="blockingOverlay"><div className="loadingCard"><span className="spinner" />Approving selected leads...</div></div> : null}

      <div className="reviewLayout">
        <aside className="filterRail">
          <h2>Filters</h2>
          <label>Search by company<input value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} placeholder="Company name" /></label>
          <label>Tier / status<select aria-label="Review filter" value={filters.tier} onChange={(event) => setFilters({ ...filters, tier: event.target.value })}>
            <option value="all">All needs-review records</option>
            <option value="approved">Approved</option>
            <option value="ready">Ready</option>
            <option value="review">Needs Review</option>
            <option value="rejected">Rejected</option>
          </select></label>
          {[
            ["reactivated", "Reactivated Hot"],
            ["metaAds", "Active Meta Ads"],
            ["hasDecisionMaker", "Has decision maker"],
            ["emailVerified", "Email verified"],
          ].map(([key, label]) => (
            <label className="checkLine" key={key}><input type="checkbox" checked={filters[key]} onChange={(event) => setFilters({ ...filters, [key]: event.target.checked })} />{label}</label>
          ))}
          <Button onClick={() => setFilters({ tier: "all", search: "", reactivated: false, metaAds: false, hasDecisionMaker: false, emailVerified: false })}>Clear filters</Button>
        </aside>

        <section className="leadListPane">
          <Card>
            <SectionHeader title="Needs Review" subtitle="Click a row to inspect details on the right.">
              <Button onClick={() => load().catch((err) => setError(err.message))} disabled={!currentRunId || approvingAll} disabledReason="Select a current run first">Refresh</Button>
              <Button variant="primary" onClick={approveAll} disabled={!batchEligible.length || approvingAll} disabledReason="Select eligible leads first" loading={approvingAll}>Approve All</Button>
            </SectionHeader>
            {!currentRunId ? <EmptyState title="No current run selected" /> : null}
            {currentRunId && !visibleNeeds.length ? <div className="notice success">No more new leads to review.</div> : null}
            <div className="leadRows">
              {visibleNeeds.map((row) => (
                <article className={`leadRow ${active?.["Lead ID"] === row["Lead ID"] ? "selected" : ""}`} key={row["Lead ID"]} onClick={() => setActiveRow(row)}>
                  <input
                    type="checkbox"
                    checked={selectedIds.has(row["Lead ID"])}
                    onClick={(event) => event.stopPropagation()}
                    onChange={(event) => setSelectedIds((ids) => {
                      const copyIds = new Set(ids);
                      if (event.target.checked) copyIds.add(row["Lead ID"]);
                      else copyIds.delete(row["Lead ID"]);
                      return copyIds;
                    })}
                  />
                  <div>
                    <strong>{row.Company}</strong>
                    <div className="badgeLine">
                      <TierBadge value={row["Lead Usefulness"]} />
                      {row.Priority && row.Priority !== "Standard" ? <StatusBadge tone={String(row.Priority).includes("Meta") ? "meta" : "hot"}>{row.Priority}</StatusBadge> : null}
                    </div>
                    <small>{row["Contact Method"]}: {row["Contact Details"]}</small>
                  </div>
                </article>
              ))}
            </div>
          </Card>
          <Card>
            <SectionHeader title="Approved / Ready to Export" subtitle="Approved records are removed from Needs Review immediately." />
            <div className="leadRows compactRows">
              {approved.map((row) => <article className="leadRow" key={row["Lead ID"]} onClick={() => setActiveRow(row)}><div><strong>{row.Company}</strong><LeadUsefulnessBadge value={row["Lead Usefulness"]} /></div></article>)}
              {!approved.length ? <EmptyState title="No approved records yet" /> : null}
            </div>
          </Card>
          {rejected.length ? <Card><SectionHeader title="Rejected" subtitle="Hidden from sales exports by default." /><p className="muted">{rejected.length} rejected/archived/duplicate records in this scope.</p></Card> : null}
        </section>

        <aside className="detailPanel">
          {active ? (
            <>
              <div className="companyHeader">
                <div className="logoStub">{String(active.Company || "?").slice(0, 2).toUpperCase()}</div>
                <div>
                  <h2>{active.Company}</h2>
                  <a href={active.Website} target="_blank" rel="noreferrer">{active.Website}</a>
                  <p className="muted">{active.Location}</p>
                </div>
              </div>
              <div className="badgeLine">
                <LeadUsefulnessBadge value={active["Lead Usefulness"]} />
                <StatusBadge tone="info">{active["Target Match"] || "Needs review"}</StatusBadge>
              </div>
              <section>
                <h3>Contact</h3>
                <dl className="definitionGrid">
                  <dt>Method</dt><dd>{active["Contact Method"]}</dd>
                  <dt>Details</dt><dd>{active["Contact Details"]}</dd>
                  <dt>Email</dt><dd>{active["Email Status"]}</dd>
                </dl>
              </section>
              <section>
                <h3>Decision Maker</h3>
                {active["Decision Maker Name"] ? <p>{active["Decision Maker Name"]}{active["Decision Maker Title"] ? `, ${active["Decision Maker Title"]}` : ""}</p> : <p className="muted">No high-confidence primary decision maker yet.</p>}
                {active["Other Decision Makers"] ? (
                  <div className="miniPanel">
                    <small>Other candidates: {active["Other Decision Makers"]}</small>
                    {active["First Other Decision Maker Source"] ? <a href={active["First Other Decision Maker Source"]} target="_blank" rel="noreferrer">Source</a> : null}
                    {active["First Other Decision Maker Name"] ? <Button onClick={() => approveDecisionMaker(active).catch((err) => setError(err.message))}>Approve as primary</Button> : null}
                  </div>
                ) : null}
              </section>
              <section>
                <h3>Triggers</h3>
                <p className="muted">{active.Priority || "Standard"} - {active["Meta Ads"] || "Meta ads not checked"}</p>
              </section>
              <section>
                <h3>Pitch</h3>
                <p>{active["Why This Is A Good Lead"]}</p>
                <p className="muted">{active["What To Check Before Contacting"]}</p>
                <p>{active["Best Next Action"]}</p>
                <CopyButton text={active["Suggested First Message"] || active["Best Next Action"]} pushToast={pushToast} />
              </section>
              <div className="actions">
                <Button variant="primary" icon={CheckCircle2} onClick={() => action(active["Lead ID"], "approve").catch((err) => setError(err.message))}>Approve</Button>
                <Button variant="danger" icon={XCircle} onClick={() => action(active["Lead ID"], "reject").catch((err) => setError(err.message))}>Reject</Button>
                <Button icon={Archive} onClick={() => action(active["Lead ID"], "save_for_later").catch((err) => setError(err.message))}>Save for Later</Button>
                <Button icon={Mail} onClick={() => action(active["Lead ID"], "do_not_export").catch((err) => setError(err.message))}>Do Not Export</Button>
              </div>
            </>
          ) : <EmptyState title="Select a lead" body="The detail panel will show contact paths, decision makers, triggers, and the suggested message." />}
        </aside>
      </div>
    </main>
  );
}
