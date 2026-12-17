"use client";

import { useEffect, useRef, useState } from "react";

// Bottom of the rail: "Sign in with Google", or the user's initial with a small menu.
export default function AccountButton({ auth }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    const close = (e) => { if (!box.current?.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  if (!auth.ready || !auth.enabled) return null;
  const me = auth.me;
  if (!me) {
    return (
      <button className="rail-btn rail-account" onClick={auth.signIn} title="Sign in with Google" aria-label="Sign in with Google">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
          <circle cx="12" cy="8" r="4" /><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" />
        </svg>
      </button>
    );
  }
  return (
    <div className="rail-account" ref={box}>
      <button className="avatar" onClick={() => setOpen(!open)} aria-expanded={open} title={me.email}>
        {(me.name || me.email)[0].toUpperCase()}
      </button>
      {open && (
        <div className="account-menu" role="menu">
          <b>{me.name || me.email}</b>
          <span>{me.email}</span>
          <span className={`role ${me.role}`}>{me.role}</span>
          <span className="muted">{me.questions_per_hour} questions per hour{me.can_save ? " · research saved" : ""}</span>
          <span className="muted">Questions are kept in an audit log for 90 days.</span>
          {me.role === "admin" && <a href="/admin">Admin: users</a>}
          {me.role === "admin" && <a href="/admin/governance">Admin: governance</a>}
          <button onClick={() => { setOpen(false); auth.signOut(); }}>Sign out</button>
        </div>
      )}
    </div>
  );
}
