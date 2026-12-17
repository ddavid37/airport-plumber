"use client";

import { useEffect, useState } from "react";
import { SignInForm } from "../components/AccountButton";
import { api, useAuth } from "../lib/auth";

const ROLES = ["viewer", "analyst", "admin"];

// Admin: everyone who signed in, their role and access. Every change is checked again by the API.
export default function Admin() {
  const auth = useAuth();
  const [users, setUsers] = useState(null);
  const [error, setError] = useState("");
  const load = () => api("/api/admin/users").then((r) => setUsers(r.users)).catch((e) => setError(e.message));
  useEffect(() => { if (auth.me?.role === "admin") load(); }, [auth.me]);

  async function change(u, patch) {
    setError("");
    try { await api(`/api/admin/users/${u.id}`, { method: "PATCH", body: patch }); load(); } catch (e) { setError(e.message); }
  }

  return (
    <main className="admin">
      <header className="admin-head">
        <a href="/" className="admin-home"><img src="/icon.svg" alt="" width="28" height="28" /> Airport Plumber</a>
        <nav><b>Users</b><a href="/admin/governance">Governance</a></nav>
      </header>
      {!auth.ready && <p><span className="spinner sm" />Loading…</p>}
      {auth.ready && !auth.enabled && <p>Sign-in is not set up on this site.</p>}
      {auth.ready && auth.enabled && !auth.me && <div className="admin-signin"><SignInForm signIn={auth.signIn} /></div>}
      {auth.me && auth.me.role !== "admin" && <p>This page is for admins.</p>}
      {error && <p className="admin-error">{error}</p>}
      {users && (
        <table className="admin-table">
          <thead><tr><th>User</th><th>Role</th><th>Access</th><th>Saved research</th><th>Last seen</th><th>Joined</th></tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className={u.disabled ? "off" : undefined}>
                <td><b>{u.name || u.email}</b><br /><small>{u.email}</small></td>
                <td>
                  <select value={u.role} disabled={u.id === auth.me.id} onChange={(e) => change(u, { role: e.target.value })}>
                    {ROLES.map((r) => <option key={r}>{r}</option>)}
                  </select>
                </td>
                <td>
                  <button className="admin-toggle" disabled={u.id === auth.me.id} onClick={() => change(u, { disabled: !u.disabled })}>
                    {u.disabled ? "Disabled · enable" : "Active · disable"}
                  </button>
                </td>
                <td>{u.conversations}</td>
                <td>{new Date(u.last_seen).toLocaleString()}</td>
                <td>{new Date(u.created_at).toLocaleDateString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
