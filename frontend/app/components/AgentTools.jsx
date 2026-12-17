"use client";

import { useEffect, useState } from "react";

// Mirrors the tool definitions in backend/tools.py (TOOL_SCHEMAS + SEARCH_SCHEMA). Keep in sync.
const WEIGHTS = ["weights", "Score weights: urgency, terminal, scale (default 50 / 30 / 20)"];
const LEAD = ["lead_time", "Build lead time in years, 1–15 (default 5)"];
const CODE = ["code", "3-letter FAA airport code, e.g. BOS"];
const TOOLS = [
  ["find_airport", "Turns a place the user names (city, airport, state) into airport codes.",
    [["query", "Text to search, e.g. 'Santa Ana' or 'TX'"]]],
  ["rank_airports", "Ranks airports by verdict, then Opportunity Score, optionally for one region or set of states.",
    [["region", "e.g. New England"], ["states", "2-letter state codes"], WEIGHTS, LEAD, ["limit", "Max rows (default 20)"], ["sort_by", "need (default) or boardings (busiest first)"]]],
  ["get_airport_profile", "Every metric for one airport, each with its source and as-of date, plus its score.",
    [CODE, WEIGHTS, LEAD]],
  ["compare_airports", "2–6 airports side by side on one topic.",
    [["codes", "2–6 airport codes"], ["topic", "all, congestion, demand, capacity or traffic_mix"], WEIGHTS, LEAD]],
  ["explain_score", "Step-by-step breakdown of one airport's verdict, unmet demand and score, with every input and formula.",
    [CODE, WEIGHTS, LEAD]],
  ["search_methodology", "RAG: finds passages in the method docs (DESIGN, DATA, IATA guidance) with pgvector and cites them. Local only for now.",
    [["query", "The method question, e.g. 'how is runway capacity estimated?'"]]],
];

export default function AgentTools() {
  const [open, setOpen] = useState(false);
  const [tool, setTool] = useState(null);
  // The rail's "How the agent works" button opens this panel.
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener("ap:open-tools", show);
    return () => window.removeEventListener("ap:open-tools", show);
  }, []);
  return (
    <div className="tools">
      <button className="tools-btn" onClick={() => setOpen(!open)}>{open ? "▾" : "▸"} How the agent works</button>
      {open && (
        <div className="tools-body">
          <p><b>LLM:</b> understands the question, picks a tool and its parameters, then explains the result. It never calculates.</p>
          <p><b>Deterministic tools:</b> plain Python over the data snapshot. They do all the math, so the same question always gives the same numbers, each with a source and date.</p>
          {TOOLS.map(([name, desc, params]) => (
            <div key={name} className="tool">
              <button className="tool-name" onClick={() => setTool(tool === name ? null : name)}>
                {tool === name ? "▾" : "▸"} <code>{name}</code>
              </button>
              <div className="tool-desc">{desc}</div>
              {tool === name && (
                <ul className="tool-params">
                  {params.map(([p, d]) => <li key={p}><code>{p}</code> {d}</li>)}
                </ul>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
