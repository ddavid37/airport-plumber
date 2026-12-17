"use client";

import { useEffect, useState } from "react";
import { api } from "../lib/auth";

// Saved research of the signed-in analyst: open a past conversation, start a new one, delete.
export default function HistoryPanel({ current, onOpen, onNew, onClose }) {
  const [list, setList] = useState(null);
  const [error, setError] = useState("");
  const load = () => api("/api/conversations").then((r) => setList(r.conversations)).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [current]);

  async function remove(id) {
    await api(`/api/conversations/${id}`, { method: "DELETE" }).catch((e) => setError(e.message));
    if (id === current) onNew();
    load();
  }
  async function removeAll() {
    if (!window.confirm("Delete all your saved research? This can't be undone.")) return;
    await api("/api/conversations", { method: "DELETE" }).catch((e) => setError(e.message));
    onNew();
    load();
  }
  async function open(id) {
    try { onOpen(await api(`/api/conversations/${id}`)); } catch (e) { setError(e.message); }
  }

  return (
    <div className="history" role="dialog" aria-label="Saved research">
      <div className="history-head">
        <b>Saved research</b>
        <button onClick={onClose} aria-label="Close">✕</button>
      </div>
      <button className="history-new" onClick={onNew}>+ New research</button>
      {error && <div className="history-error">{error}</div>}
      {list === null && !error && <div className="history-empty"><span className="spinner sm" />Loading…</div>}
      {list?.length === 0 && <div className="history-empty">No saved research yet. Your questions and answers are saved here.</div>}
      <div className="history-list">
        {list?.map((c) => (
          <div key={c.id} className={`history-item${c.id === current ? " on" : ""}`}>
            <button className="history-open" onClick={() => open(c.id)}>
              <span>{c.title}</span>
              <small>{new Date(c.updated_at).toLocaleString()}</small>
            </button>
            <button className="history-del" onClick={() => remove(c.id)} aria-label={`Delete ${c.title}`} title="Delete">🗑</button>
          </div>
        ))}
      </div>
      {list?.length > 0 && <button className="history-clear" onClick={removeAll}>Delete all my research</button>}
    </div>
  );
}
