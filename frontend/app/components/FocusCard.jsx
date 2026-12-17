"use client";

import { VERDICTS, focusLabel } from "./MapToolbar";

const fly = (code) => window.dispatchEvent(new CustomEvent("ap:fly", { detail: code }));

// Summary of the focus area, straight from the data snapshot (no model involved).
export default function FocusCard({ focus, regions, inFocus, asOf, onClear }) {
  if (!focus.length) return null;
  const top = [...inFocus].filter((a) => a.opportunity_score != null)
    .sort((a, b) => b.opportunity_score - a.opportunity_score).slice(0, 3);
  return (
    <div className="focus-card">
      <div className="fc-head">
        <b>{focusLabel(focus, regions)}</b>
        <span>{inFocus.length} hub airport{inFocus.length === 1 ? "" : "s"}</span>
        <button onClick={onClear} aria-label="Clear the focus area" title="Back to all US">✕</button>
      </div>
      <div className="fc-mix">
        {VERDICTS.map((v) => {
          const n = inFocus.filter((a) => a.verdict === v).length;
          return n ? <span key={v} className={`badge ${{ "Need now": "now", "Need later": "later", "Not needed": "no" }[v]}`}>{v} {n}</span> : null;
        })}
      </div>
      {top.length > 0 && (
        <>
          <div className="fc-label">Top by Opportunity Score</div>
          {top.map((a) => (
            <button key={a.code} className="fc-row" onClick={() => fly(a.code)} title={`Show ${a.code} on the map`}>
              <b>{a.code}</b> <span>{a.city}</span> <span className="fc-score">{a.opportunity_score.toFixed(1)}</span>
            </button>
          ))}
        </>
      )}
      <div className="fc-src">Source: data snapshot{asOf ? ` of ${asOf.slice(0, 10)}` : ""} (FAA, BTS)</div>
    </div>
  );
}
