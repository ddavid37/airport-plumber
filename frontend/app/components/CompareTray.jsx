"use client";

export const MAX_COMPARE = 6;

// Airports picked for comparison (from the map popups), at the bottom of the map.
export default function CompareTray({ codes, onRemove, onClear, onOpen, onAsk }) {
  if (!codes.length) return null;
  return (
    <div className="tray" role="region" aria-label="Compare">
      <span className="tray-k">Compare</span>
      {codes.map((c) => (
        <span key={c} className="tray-chip">{c}<button onClick={() => onRemove(c)} aria-label={`Remove ${c}`}>×</button></span>
      ))}
      {codes.length < MAX_COMPARE && <span className="tray-hint">Add up to {MAX_COMPARE} from the map</span>}
      <button className="tb-btn" onClick={onOpen} disabled={codes.length < 2}>Side by side</button>
      <button className="tb-btn primary" onClick={onAsk} disabled={codes.length < 2}>Ask the agent</button>
      <button className="tray-clear" onClick={onClear} aria-label="Clear the comparison">Clear</button>
    </div>
  );
}
