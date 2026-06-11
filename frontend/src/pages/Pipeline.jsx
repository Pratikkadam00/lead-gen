import React, { useEffect, useState } from "react";
import { CalendarClock, MessageCircle, PhoneCall, RefreshCw } from "lucide-react";
import { api } from "../api.js";
import { PIPELINE_STATUSES } from "../data.js";
import { Button, Card, DataTable, EmptyState, ErrorState, KpiCard, PageHeader, SectionHeader, StatusBadge } from "../components/ui.jsx";

function pipelineRows(rows = []) {
  return rows.map((row) => ({
    "Lead ID": row.lead_id,
    Company: row.company,
    Website: row.website,
    Location: row.location,
    "Contact Status": row.contact_status?.replaceAll("_", " ") || "not contacted",
    "Contact Method": row.contact_channel_used || "Not logged",
    "Contact Details": row.last_contacted_at || row.next_follow_up_at || "",
    "Best Next Action": row.next_follow_up_at ? "Follow up on the selected date." : "Choose a manual follow-up action.",
    "Last Checked": row.last_contacted_at || "",
  }));
}

export function PipelinePage({ pushToast }) {
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState("");
  const [activeLead, setActiveLead] = useState(null);
  const [activeAction, setActiveAction] = useState("log_contact");
  const [channel, setChannel] = useState("email");
  const [replyInterested, setReplyInterested] = useState("true");
  const [followUpDate, setFollowUpDate] = useState("");
  const [nextStatus, setNextStatus] = useState("contacted");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  async function load() {
    const data = await api.pipeline();
    setPayload(data);
    setError("");
  }

  useEffect(() => {
    let alive = true;
    async function refresh() {
      try {
        const data = await api.pipeline();
        if (!alive) return;
        setPayload(data);
        setError("");
      } catch (err) {
        if (alive) setError(err.message || String(err));
      }
    }
    refresh();
    const timer = window.setInterval(refresh, 10000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);

  async function submitAction() {
    if (!activeLead?.lead_id) return;
    setSaving(true);
    try {
      if (activeAction === "log_contact") {
        await api.logContact(activeLead.lead_id, { channel, notes });
        pushToast?.("Contact logged", "success");
      } else if (activeAction === "log_reply") {
        await api.logReply(activeLead.lead_id, { interested: replyInterested === "true", notes });
        pushToast?.("Reply logged", "success");
      } else if (activeAction === "set_follow_up") {
        await api.setFollowUp(activeLead.lead_id, { date: followUpDate, notes });
        pushToast?.("Follow-up saved", "success");
      } else {
        await api.updateOutreachStatus(activeLead.lead_id, { status: nextStatus, notes });
        pushToast?.("Status updated", "success");
      }
      setNotes("");
      await load();
    } catch (err) {
      setError(err.message || String(err));
      pushToast?.(err.message || String(err), "danger");
    } finally {
      setSaving(false);
    }
  }

  const counts = payload?.summary?.counts || {};
  const dueRows = pipelineRows(payload?.due_this_week || []);
  const staleRows = pipelineRows(payload?.stale_no_reply || []);
  const recentRows = pipelineRows(payload?.recently_contacted || []);
  const allRows = [
    ...(payload?.summary?.groups?.not_contacted || []),
    ...(payload?.summary?.groups?.contacted || []),
    ...(payload?.summary?.groups?.replied || []),
    ...(payload?.summary?.groups?.meetings || []),
    ...(payload?.summary?.groups?.closed || []),
  ];

  return (
    <main>
      <PageHeader title="Pipeline" subtitle="Track manual contacts, replies, and follow-ups. This app never sends outreach.">
        <StatusBadge tone="info">Manual tracking only</StatusBadge>
      </PageHeader>
      <ErrorState error={error} onRetry={() => load().catch((err) => setError(err.message))} />
      <div className="grid four">
        <KpiCard title="Not Contacted" value={counts.not_contacted || 0} tone="warning" icon={PhoneCall} />
        <KpiCard title="Contacted" value={counts.contacted || 0} tone="info" icon={MessageCircle} />
        <KpiCard title="Replied" value={(counts.replied_interested || 0) + (counts.replied_not_interested || 0)} tone="success" />
        <KpiCard title="Due This Week" value={dueRows.length} tone="warning" icon={CalendarClock} />
      </div>
      <Card>
        <SectionHeader title="Due This Week" subtitle="Leads with a follow-up date in the next 7 days.">
          <Button icon={RefreshCw} onClick={() => load().catch((err) => setError(err.message))}>Refresh Pipeline</Button>
        </SectionHeader>
        <DataTable rows={dueRows} columns={["Lead ID", "Company", "Location", "Contact Status", "Contact Method", "Contact Details", "Best Next Action"]} compact />
      </Card>
      <Card>
        <h2>Quick Actions</h2>
        <div className="pipelineList">
          {allRows.slice(0, 50).map((lead) => (
            <article className="reviewItem" key={lead.lead_id}>
              <div>
                <strong>{lead.company}</strong> <StatusBadge tone={lead.contact_status === "not_contacted" ? "warning" : "info"}>{lead.contact_status?.replaceAll("_", " ") || "not contacted"}</StatusBadge>
                <p>{lead.website}</p>
                <small>{lead.next_follow_up_at ? `Next follow-up: ${lead.next_follow_up_at}` : "No follow-up date set"}</small>
              </div>
              <div className="actions">
                <Button onClick={() => { setActiveLead(lead); setActiveAction("log_contact"); }}>Log Contact</Button>
                <Button onClick={() => { setActiveLead(lead); setActiveAction("log_reply"); }}>Log Reply</Button>
                <Button onClick={() => { setActiveLead(lead); setActiveAction("set_follow_up"); }}>Set Follow-up</Button>
                <Button onClick={() => { setActiveLead(lead); setActiveAction("update_status"); }}>Update Status</Button>
              </div>
            </article>
          ))}
          {!allRows.length ? <EmptyState title="No leads in the manual outreach pipeline yet." /> : null}
        </div>
        {activeLead ? (
          <div className="inlinePanel">
            <SectionHeader title={activeLead.company} subtitle="Selected action updates local CRM status only.">
              <Button onClick={() => setActiveLead(null)}>Close</Button>
            </SectionHeader>
            <div className="formGrid">
              <label>Action<select value={activeAction} onChange={(event) => setActiveAction(event.target.value)}>
                <option value="log_contact">Log Contact</option>
                <option value="log_reply">Log Reply</option>
                <option value="set_follow_up">Set Follow-up</option>
                <option value="update_status">Update Status</option>
              </select></label>
              {activeAction === "log_contact" ? <label>Channel<select value={channel} onChange={(event) => setChannel(event.target.value)}><option value="email">Email</option><option value="whatsapp">WhatsApp</option><option value="phone">Phone</option><option value="linkedin">LinkedIn</option><option value="other">Other</option></select></label> : null}
              {activeAction === "log_reply" ? <label>Reply type<select value={replyInterested} onChange={(event) => setReplyInterested(event.target.value)}><option value="true">Interested</option><option value="false">Not interested</option></select></label> : null}
              {activeAction === "set_follow_up" ? <label>Follow-up date<input type="date" value={followUpDate} onChange={(event) => setFollowUpDate(event.target.value)} /></label> : null}
              {activeAction === "update_status" ? <label>Status<select value={nextStatus} onChange={(event) => setNextStatus(event.target.value)}>{PIPELINE_STATUSES.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label> : null}
              <label>Notes<input value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Optional operator note" /></label>
            </div>
            <Button variant="primary" loading={saving} onClick={submitAction}>Save Pipeline Update</Button>
          </div>
        ) : null}
      </Card>
      <Card><h2>Stale, No Reply</h2><DataTable rows={staleRows} columns={["Lead ID", "Company", "Contact Status", "Contact Method", "Contact Details", "Best Next Action"]} compact /></Card>
      <Card><h2>Recently Contacted</h2><DataTable rows={recentRows} columns={["Lead ID", "Company", "Contact Status", "Contact Method", "Contact Details", "Last Checked"]} compact /></Card>
    </main>
  );
}
