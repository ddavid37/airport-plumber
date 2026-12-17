"use client";

import { memo, startTransition, useCallback, useEffect, useRef, useState } from "react";
import { parseMarkdownTable } from "../lib/tables";
import { authHeaders } from "../lib/auth";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const EXAMPLES = [
  "Which airports in New England are strong candidates for terminal expansion?",
  "Compare LA and Santa Ana airport congestion levels.",
  "What is the percentage of long haul flights out of Anchorage airport?",
  "What is the unmet flight demand in SFO airport and why?",
  "Review and compare the airports near Washington DC.",
  "What are the top 5 busiest airports in the US?",
];

// FastAPI errors: detail is a string, or a list of validation errors.
function errorText(body, fallback) {
  const d = body?.detail;
  if (Array.isArray(d)) return d.map((e) => e.msg).join("; ");
  return typeof d === "string" ? d : fallback;
}

const describe = (t) => `${t.name}(${Object.entries(t.args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})${t.error ? " → error" : ""}`;

const PREVIEW_ROWS = 3;

// A table in an answer: a glimpse of the first rows, and a button that opens it full size over the map.
function TablePreview({ node, children, content, onOpen }) {
  const [start, end] = [node?.position?.start?.offset, node?.position?.end?.offset];
  const parsed = start != null ? parseMarkdownTable(content.slice(start, end)) : null;
  const n = parsed?.rows.length || 0;
  return (
    <div className={`tbl${n > PREVIEW_ROWS ? " clipped" : ""}`}>
      <table>{children}</table>
      {parsed && (
        <button className="tbl-open" onClick={() => onOpen(parsed)}>
          {n > PREVIEW_ROWS ? `Open all ${n} rows` : "Open as table"} · sort · export
        </button>
      )}
    </div>
  );
}

// Memoized: Markdown is parsed once per message, not on every keystroke or click.
const Message = memo(function Message({ m, onTable, onFlow }) {
  return (
    <div className={`msg ${m.role}`}>
      {m.role === "assistant"
        ? <div className="md"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{
            table: ({ node, children }) => <TablePreview node={node} content={m.content} onOpen={onTable}>{children}</TablePreview>,
          }}>{m.content}</ReactMarkdown></div>
        : <div>{m.content}</div>}
      {m.role === "assistant" && m.flow && (
        <button className="flow-btn" onClick={() => onFlow(m)}>
          <span className="flow-btn-dots"><i className="d" /><i className="p" /><i className="d" /></span>
          How this answer was made
        </button>
      )}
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
  );
});

export default function Chat({ coverage, onMap, ask, onCollapse, focus = [], focusName = "", onTable, onFlow, load, onConversation }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  const recorder = useRef(null);
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [canListen, setCanListen] = useState(false);
  const [micError, setMicError] = useState("");
  const [conversationId, setConversationId] = useState(null);

  // A saved conversation opened from the history panel (or a new, empty one).
  useEffect(() => {
    if (!load) return;
    setConversationId(load.id);
    setMessages(load.messages.map((m) => m.role === "user" ? { role: "user", content: m.content } : {
      role: "assistant", content: m.content, tools: m.meta?.tool_calls, model: m.meta?.model, fallbacks: m.meta?.fallbacks,
      unverified: m.meta?.unverified_numbers, flow: m.meta?.flow, highlight: m.meta?.map?.highlight || [],
    }));
    // Each saved answer's question is the user message before it (for the flow view).
    setMessages((ms) => ms.map((m, i) => (m.role === "assistant" ? { ...m, question: ms[i - 1]?.content } : m)));
  }, [load]);
  // Stable, so memoized messages don't re-render when the parent does.
  const tableRef = useRef(onTable);
  tableRef.current = onTable;
  const flowRef = useRef(onFlow);
  flowRef.current = onFlow;
  const openFlow = useCallback((m) => flowRef.current?.(m), []);
  const openTable = useCallback((t) => tableRef.current?.({ ...t, title: "Table from the agent's answer",
    source: "From the agent's answer; each number traces to a tool call shown under the answer." }), []);

  // Voice input: record in the browser, transcribe on the backend (Whisper on Groq).
  // The text goes into the input box for the user to check before sending.
  useEffect(() => setCanListen(!!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined"), []);

  async function toggleListening() {
    if (listening) return recorder.current.stop();
    setMicError("");
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      return setMicError("Microphone blocked: allow it for this site in the browser (and for the browser in macOS Settings → Privacy → Microphone).");
    }
    const rec = new MediaRecorder(stream);
    const chunks = [];
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      setListening(false);
      setTranscribing(true);
      try {
        const type = rec.mimeType || "audio/webm";
        const form = new FormData();
        form.append("audio", new Blob(chunks, { type }), type.includes("mp4") ? "question.mp4" : "question.webm");
        const r = await fetch("/api/transcribe", { method: "POST", body: form });
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errorText(body, r.statusText));
        setInput(body.text || "");
        if (!body.text) setMicError("No speech heard. Try again.");
      } catch (e) {
        setMicError(`Voice input failed: ${e.message}`);
      } finally {
        setTranscribing(false);
      }
    };
    recorder.current = rec;
    rec.start();
    setListening(true);
  }

  // A question sent from the map ("Ask the agent about DFW").
  useEffect(() => { if (ask) send(ask.text); }, [ask]); // eslint-disable-line react-hooks/exhaustive-deps

  async function send(text) {
    if (!text.trim() || busy) return;
    const timer = new AbortController();
    const timeout = setTimeout(() => timer.abort(), 75_000);
    let past = messages.filter((m) => m.role !== "error");
    if (past.at(-1)?.role === "user" && past.at(-1).content === text) past = past.slice(0, -1);  // a retry
    const history = [...past, { role: "user", content: text }];
    setMessages(history);
    setInput("");
    setBusy(true);
    let r;
    try {
      r = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...(await authHeaders()) },
        body: JSON.stringify({ messages: history.map(({ role, content }) => ({ role, content })), focus_states: focus,
                               conversation_id: conversationId }),
        signal: timer.signal,
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errorText(body, r.statusText));
      // Low priority, so a long answer and the map update don't block clicks and typing.
      startTransition(() => {
        setMessages([...history, { role: "assistant", content: body.reply, tools: body.tool_calls, unverified: body.unverified_numbers,
                                      model: body.model, fallbacks: body.fallbacks, flow: body.flow, question: text,
                                      highlight: body.map?.highlight || [], blocked_by: body.blocked_by }]);
        onMap(body.map);
      });
      if (body.conversation_id && body.conversation_id !== conversationId) {
        setConversationId(body.conversation_id);
        onConversation?.(body.conversation_id);
      }
    } catch (e) {
      const content = e.name === "AbortError" ? "No answer after 75 seconds. The service may be busy."
        : r?.status === 429 ? e.message  // a usage limit: the message says when to come back
        : r?.status >= 500 ? `The service is having trouble right now. ${e.message}`
        : `Error: ${e.message}`;
      setMessages([...history, { role: "error", content, retry: r?.status !== 429 ? text : null }]);
    } finally {
      clearTimeout(timeout);
      setBusy(false);
    }
  }

  return (
    <section className="chat">
      <header>
        <div className="chat-title">
          <h1>Airport Plumber</h1>
          <button className="chat-collapse" onClick={onCollapse} title="Hide the chat" aria-label="Hide the chat">›</button>
        </div>
        <p>
          An AI tool for spotting investment opportunities at US hub airports. It pulls official aviation data,
          scores airports with deterministic tools, and uses a frontier model to explain the results on the map.
          Ask by chat or voice. Every answer shows its data, assumptions and limits.
        </p>
      </header>
      <div className="messages">
        {messages.length === 0 && (
          <div className="examples">
            <div className="examples-label">Example questions</div>
            {EXAMPLES.map((q, i) => <button key={q} style={{ animationDelay: `${120 + i * 60}ms` }} onClick={() => send(q)}>{q}</button>)}
          </div>
        )}
        {messages.map((m, i) => (
          <Message key={i} m={m} onTable={openTable} onFlow={openFlow} />
        ))}
        {!busy && messages.at(-1)?.retry && (
          <button className="retry" onClick={() => send(messages.at(-1).retry)}>Try again</button>
        )}
        {busy && <div className="msg assistant thinking"><span className="spinner sm" aria-hidden="true" />Thinking…</div>}
        <div ref={end} />
      </div>
      {micError && <div className="mic-error">{micError}</div>}
      {focus.length > 0 && <div className="focus-note">Focus: <b>{focusName}</b> · answers stay in this area</div>}
      <form onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <input value={input} onChange={(e) => setInput(e.target.value)}
               placeholder={listening ? "Listening… click 🎤 to stop" : transcribing ? "Transcribing…" : "Ask about US hub airports…"} maxLength={2000} />
        {canListen && (
          <button type="button" className={`mic${listening ? " on" : ""}`} onClick={toggleListening}
                  disabled={busy || transcribing} title={listening ? "Stop listening" : "Speak your question"}
                  aria-label={listening ? "Stop listening" : "Speak your question"}>🎤</button>
        )}
        <button disabled={busy || !input.trim()}>Send</button>
      </form>
    </section>
  );
}
