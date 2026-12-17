"use client";

// Email sign-in (magic link) through Supabase Auth. The browser only holds the session; the API checks the
// token with Supabase on every request and reads the role from its own database.

import { useCallback, useEffect, useState } from "react";

let clientPromise;
function supabase() {
  clientPromise ??= fetch("/api/auth/config")
    .then((r) => r.json())
    .then(async (c) => {
      if (!c.enabled) return null;
      const { createClient } = await import("@supabase/supabase-js");
      return createClient(c.supabase_url, c.publishable_key, { auth: { flowType: "pkce", persistSession: true, detectSessionInUrl: true } });
    })
    .catch(() => null);
  return clientPromise;
}

export async function authHeaders() {
  const c = await supabase();
  if (!c) return {};
  const { data } = await c.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

// fetch() with the sign-in token, JSON in and out; throws with the API's message on errors.
export async function api(path, { method = "GET", body } = {}) {
  const r = await fetch(path, {
    method, body: body && JSON.stringify(body),
    headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(await authHeaders()) },
  });
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof out.detail === "string" ? out.detail : r.statusText);
  return out;
}

export function useAuth() {
  const [state, setState] = useState({ ready: false, enabled: false, me: null });
  const load = useCallback(async (session) => {
    if (!session) return setState({ ready: true, enabled: true, me: null });
    try {
      setState({ ready: true, enabled: true, me: await api("/api/me") });
    } catch (e) {
      setState({ ready: true, enabled: true, me: null, error: e.message });
    }
  }, []);

  useEffect(() => {
    let sub;
    supabase().then(async (c) => {
      if (!c) return setState({ ready: true, enabled: false, me: null });
      const { data } = await c.auth.getSession();
      await load(data.session);
      sub = c.auth.onAuthStateChange((event, session) => {
        if (event === "SIGNED_IN" || event === "SIGNED_OUT") load(session);
      }).data.subscription;
    });
    return () => sub?.unsubscribe();
  }, [load]);

  // Sends a one-time sign-in link to the email; clicking it comes back here signed in.
  const signIn = useCallback(async (email) => {
    const c = await supabase();
    if (!c) throw new Error("Sign-in is not set up");
    const { error } = await c.auth.signInWithOtp({ email, options: { emailRedirectTo: window.location.origin + window.location.pathname } });
    if (error) throw new Error(error.message);
  }, []);
  const signOut = useCallback(async () => {
    const c = await supabase();
    await c?.auth.signOut();
  }, []);
  return { ...state, signIn, signOut };
}
