"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const EXAMPLES = [
  "Which airports in New England are strong candidates for terminal expansion?",
  "Compare LA and Santa Ana airport congestion levels.",
  "What is the percentage of long haul flights out of Anchorage airport?",
  "What is the unmet flight demand in SFO airport and why?",
];

// FastAPI errors: detail is a string, or a list of validation errors.
function errorText(body, fallback) {
  const d = body?.detail;
  if (Array.isArray(d)) return d.map((e) => e.msg).join("; ");
  return typeof d === "string" ? d : fallback;
}

const describe = (t) => `${t.name}(${Object.entries(t.args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})${t.error ? " → error" : ""}`;

export default function Chat({ coverage, onMap }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);

  useEffect(() => end.current?.scrollIntoView({ behavior: "smooth" }), [messages, busy]);

  async function send(text) {
    if (!text.trim() || busy) return;
    const history = [...messages.filter((m) => m.role !== "error"), { role: "user", content: text }];
    setMessages(history);
    setInput("");
    setBusy(true);
    try {
      const r = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: history.map(({ role, content }) => ({ role, content })) }),
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errorText(body, r.statusText));
      setMessages([...history, { role: "assistant", content: body.reply, tools: body.tool_calls, unverified: body.unverified_numbers,
                                    model: body.model, fallbacks: body.fallbacks }]);
      onMap(body.map);
    } catch (e) {
      setMessages([...history, { role: "error", content: `Error: ${e.message}` }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="chat">
      <header>
        <h1>Airport investment screening</h1>
        <p>{coverage || "Loading…"} Screening only, not investment advice.</p>
      </header>
      <div className="messages">
        {messages.length === 0 && (
          <div className="examples">
            {EXAMPLES.map((q) => <button key={q} onClick={() => send(q)}>{q}</button>)}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.role === "assistant"
              ? <div className="md"><ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown></div>
              : <div>{m.content}</div>}
            {m.tools?.length > 0 && <div className="trace">Tools: {m.tools.map(describe).join("; ")}</div>}
            {m.model && (
              <div className="trace">
                Model: {m.model}
                {m.fallbacks?.length > 0 && ` (after: ${m.fallbacks.map((f) => f.provider).join(", ")})`}
              </div>
            )}
            {m.unverified?.length > 0 && (
              <div className="unverified">Not found in tool results (check): {m.unverified.join(", ")}</div>
            )}
          </div>
        ))}
        {busy && <div className="msg assistant">Thinking…</div>}
        <div ref={end} />
      </div>
      <form onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask about US hub airports…" maxLength={2000} />
        <button disabled={busy || !input.trim()}>Send</button>
      </form>
    </section>
  );
}
