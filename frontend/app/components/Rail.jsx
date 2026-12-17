"use client";

import { useState } from "react";

const MCP_URL = "https://airplumb.live/api/mcp";
const MCP_CMD = `claude mcp add --transport http airport-plumber ${MCP_URL}`;

// Small line icons (24px grid, stroke = currentColor).
const Icon = ({ d }) => (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
);
const ICONS = {
  map: <Icon d={<><path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z" /><path d="M9 4v14M15 6v14" /></>} />,
  chat: <Icon d={<path d="M4 5h16v11H9l-5 4V5z" />} />,
  how: <Icon d={<><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5V14M12 17.5v.01" /></>} />,
  mcp: <Icon d={<><path d="M8 7 3 12l5 5M16 7l5 5-5 5" /><path d="M13 5l-2 14" /></>} />,
};

// Slim icon rail: logo, then shortcuts. Events keep the map and chat components unchanged.
export default function Rail() {
  const [mcp, setMcp] = useState(false);
  const [copied, setCopied] = useState(false);
  const send = (name) => window.dispatchEvent(new Event(name));
  const items = [
    ["map", "Map: show all airports", () => send("ap:reset-map")],
    ["chat", "Chat: ask a question", () => document.querySelector(".chat form input")?.focus()],
    ["how", "How the agent works", () => send("ap:open-tools")],
    ["mcp", "Use with your AI (MCP)", () => setMcp(!mcp)],
  ];
  async function copy() {
    try { await navigator.clipboard.writeText(MCP_CMD); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch {}
  }
  return (
    <nav className="rail" aria-label="Main">
      <img className="rail-logo" src="/icon.svg" alt="Airport Plumber" width="34" height="34" />
      {items.map(([key, label, onClick]) => (
        <button key={key} className={`rail-btn${key === "mcp" && mcp ? " on" : ""}`} onClick={onClick}
                title={label} aria-label={label}>{ICONS[key]}</button>
      ))}
      {mcp && (
        <div className="rail-pop" role="dialog" aria-label="Use with your AI">
          <b>Use these tools from your own AI</b>
          <p>Airport Plumber is an MCP server. Add it to Claude Code (or any MCP client):</p>
          <code>{MCP_CMD}</code>
          <div className="rail-pop-row">
            <button onClick={copy}>{copied ? "Copied" : "Copy command"}</button>
            <button onClick={() => setMcp(false)}>Close</button>
          </div>
        </div>
      )}
    </nav>
  );
}
