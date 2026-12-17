"use client";

import { useEffect, useState } from "react";
import { SignInForm } from "../../components/AccountButton";
import { api, useAuth } from "../../lib/auth";

const STATUS = { answered: "ok", blocked: "bad", limited: "warn", error: "bad", ok: "ok" };
const sum = (rows, k) => rows.reduce((t, r) => t + Number(r[k] || 0), 0);

// Small bar chart of one per-day series.
function Bars({ rows, k, label }) {
  const max = Math.max(1, ...rows.map((r) => Number(r[k] || 0)));
  return (
    <div className="gov-chart">
      <div className="gov-chart-label">{label}</div>
      <div className="gov-bars">
        {rows.map((r) => (
          <div key={r.day} className="gov-bar" title={`${r.day}: ${Number(r[k]).toLocaleString()}`}>
            <span style={{ height: `${(100 * Number(r[k] || 0)) / max}%` }} />
          </div>
        ))}
      </div>
      <div className="gov-axis"><span>{rows[0]?.day}</span><span>{rows.at(-1)?.day}</span></div>
    </div>
  );
}

// Admin: what the agent did, from the append-only audit log (questions, outcomes, tokens, models).
export default function Governance() {
  const auth = useAuth();
  const [days, setDays] = useState(14);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);
  useEffect(() => {
    if (auth.me?.role !== "admin") return;
    setData(null);
    api(`/api/admin/governance?days=${days}`).then(setData).catch((e) => setError(e.message));
  }, [auth.me, days]);

  const rows = data?.per_day || [];
  const cards = [
    ["Questions", sum(rows, "questions")],
    ["Answered", sum(rows, "answered")],
    ["Blocked (Prompt Shields)", sum(rows, "blocked")],
    ["Over a usage limit", sum(rows, "limited")],
    ["Errors", sum(rows, "errors")],
    ["Answers with flagged numbers", sum(rows, "flagged")],
    ["Answered by a fallback model", sum(rows, "fallbacks")],
    ["Model tokens", sum(rows, "tokens")],
  ];

  return (
    <main className="admin">
      <header className="admin-head">
        <a href="/" className="admin-home"><img src="/icon.svg" alt="" width="28" height="28" /> Airport Plumber</a>
        <nav><a href="/admin">Users</a><b>Governance</b></nav>
      </header>
      {!auth.ready && <p><span className="spinner sm" />Loading…</p>}
      {auth.ready && !auth.enabled && <p>Sign-in is not set up on this site.</p>}
      {auth.ready && auth.enabled && !auth.me && <div className="admin-signin"><SignInForm signIn={auth.signIn} /></div>}
      {auth.me && auth.me.role !== "admin" && <p>This page is for admins.</p>}
      {error && <p className="admin-error">{error}</p>}
      {auth.me?.role === "admin" && (
        <>
          <div className="gov-top">
            <p className="gov-note">From the audit log: one row per question and per admin change. Rows can't be edited, and
              can't be deleted for 90 days. Each answer links to its full trace in Langfuse.</p>
            <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[7, 14, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}
            </select>
          </div>
          {!data && !error && <p><span className="spinner sm" />Loading…</p>}
          {data && (
            <>
              <div className="gov-cards">
                {cards.map(([label, value]) => <div key={label} className="gov-card"><b>{value.toLocaleString()}</b><span>{label}</span></div>)}
              </div>
              {rows.length > 0 ? (
                <div className="gov-charts">
                  <Bars rows={rows} k="questions" label="Questions per day" />
                  <Bars rows={rows} k="tokens" label="Model tokens per day" />
                  <Bars rows={rows} k="people" label="People per day" />
                </div>
              ) : <p className="gov-note">No questions in this period yet.</p>}
              <h3>Most active</h3>
              <table className="admin-table">
                <thead><tr><th>Who</th><th>Role</th><th>Questions</th><th>Tokens</th><th>Last</th></tr></thead>
                <tbody>{data.top_users.map((u) => (
                  <tr key={u.actor}><td>{u.actor.startsWith("visitor:") ? "Visitor (anonymous)" : u.actor}</td><td>{u.role || "visitor"}</td>
                    <td>{u.questions}</td><td>{Number(u.tokens).toLocaleString()}</td><td>{new Date(u.last).toLocaleString()}</td></tr>
                ))}</tbody>
              </table>
              <h3>Latest events</h3>
              <table className="admin-table gov-events">
                <thead><tr><th>When</th><th>Who</th><th>Event</th><th>Outcome</th><th>Details</th><th>Trace</th></tr></thead>
                <tbody>{data.recent.map((e, i) => {
                  const d = e.detail || {};
                  return (
                    <tr key={i} onClick={() => setOpen(open === i ? null : i)}>
                      <td>{new Date(e.at).toLocaleString()}</td>
                      <td>{e.actor.startsWith("visitor:") ? "Visitor" : e.actor}</td>
                      <td>{e.kind === "question" ? <span className="gov-q">{d.question}</span> : `${e.kind}: ${JSON.stringify(d.after)}`}</td>
                      <td><span className={`gov-status ${STATUS[e.status] || ""}`}>{e.status}</span>
                        {d.unverified_numbers?.length > 0 && <span className="gov-status warn">flagged</span>}</td>
                      <td>{open === i
                        ? <pre>{JSON.stringify(d, null, 2)}</pre>
                        : e.kind === "question" ? `${d.tools?.length || 0} tools · ${d.tokens || 0} tokens · ${d.model || ""}` : ""}</td>
                      <td>{e.trace_url ? <a href={e.trace_url} target="_blank" rel="noopener noreferrer" onClick={(ev) => ev.stopPropagation()}>Open ↗</a> : ""}</td>
                    </tr>
                  );
                })}</tbody>
              </table>
            </>
          )}
        </>
      )}
    </main>
  );
}
