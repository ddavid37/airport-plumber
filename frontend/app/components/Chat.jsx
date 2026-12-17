"use client";

import { memo, startTransition, useEffect, useRef, useState } from "react";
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

// Memoized: Markdown is parsed once per message, not on every keystroke or click.
const Message = memo(function Message({ m }) {
  return (
    <div className={`msg ${m.role}`}>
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
  );
});

export default function Chat({ coverage, onMap, ask, onCollapse }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  const recorder = useRef(null);
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [canListen, setCanListen] = useState(false);
  const [micError, setMicError] = useState("");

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
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: history.map(({ role, content }) => ({ role, content })) }),
        signal: timer.signal,
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errorText(body, r.statusText));
      // Low priority, so a long answer and the map update don't block clicks and typing.
      startTransition(() => {
        setMessages([...history, { role: "assistant", content: body.reply, tools: body.tool_calls, unverified: body.unverified_numbers,
                                      model: body.model, fallbacks: body.fallbacks }]);
        onMap(body.map);
      });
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
          <Message key={i} m={m} />
        ))}
        {!busy && messages.at(-1)?.retry && (
          <button className="retry" onClick={() => send(messages.at(-1).retry)}>Try again</button>
        )}
        {busy && <div className="msg assistant thinking"><span className="spinner sm" aria-hidden="true" />Thinking…</div>}
        <div ref={end} />
      </div>
      {micError && <div className="mic-error">{micError}</div>}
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
