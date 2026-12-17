"use client";

import { useEffect, useRef, useState } from "react";

// Email in, one-time link out. Nothing to remember, no password stored anywhere.
export function SignInForm({ signIn }) {
  const [email, setEmail] = useState("");
  const [state, setState] = useState("");  // "" | "sending" | "sent" | error text
  async function submit(e) {
    e.preventDefault();
    setState("sending");
    try { await signIn(email.trim()); setState("sent"); } catch (err) { setState(err.message); }
  }
  return (
    <form className="account-menu signin" onSubmit={submit}>
      <b>Sign in</b>
      {state === "sent" ? (
        <span>Check <b>{email}</b> for a sign-in link. You can close this.</span>
      ) : (
        <>
          <span>Save your research and get higher limits. We email you a one-time link.</span>
          <input type="email" required autoFocus placeholder="you@company.com" value={email} onChange={(e) => setEmail(e.target.value)} />
          <button disabled={state === "sending"}>{state === "sending" ? "Sending…" : "Email me a link"}</button>
          {state && state !== "sending" && <span className="signin-error">{state}</span>}
        </>
      )}
    </form>
  );
}

// Bottom of the rail: a sign-in form, or the user's initial with a small menu.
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
      <div className="rail-account" ref={box}>
        <button className="rail-btn" onClick={() => setOpen(!open)} title="Sign in" aria-label="Sign in" aria-expanded={open}>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
            <circle cx="12" cy="8" r="4" /><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" />
          </svg>
        </button>
        {open && <SignInForm signIn={auth.signIn} />}
      </div>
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
