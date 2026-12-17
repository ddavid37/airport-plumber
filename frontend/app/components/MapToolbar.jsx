"use client";

import { useEffect, useRef, useState } from "react";

export const VERDICTS = ["Need now", "Need later", "Not needed"];
export const SIZES = [["large hub", "Large"], ["medium hub", "Medium"], ["small hub", "Small"]];
export const MIN_SCORES = [0, 25, 50, 75];
const MAX_ASK = 20;

// The focus area's label: a region's name when the states match one exactly.
export function focusLabel(states, regions) {
  if (!states.length) return "All US";
  const key = [...states].sort().join();
  const region = Object.entries(regions || {}).find(([, s]) => [...s].sort().join() === key);
  if (region) return region[0];
  return states.length <= 3 ? states.join(", ") : `${states.length} states`;
}

function Chip({ on, onClick, children, title }) {
  return <button type="button" className={`chip${on ? " on" : ""}`} onClick={onClick} title={title} aria-pressed={on}>{children}</button>;
}

// Over the map: the focus area picker and Blaise-style filter chips, with the match count and actions.
export default function MapToolbar({ airports, regions, focus, setFocus, filters, setFilters, matches, inFocus, onTable, onAsk, children }) {
  const [open, setOpen] = useState(null); // "focus" | "filters" | null
  const box = useRef(null);
  useEffect(() => {
    const close = (e) => { if (!box.current?.contains(e.target)) setOpen(null); };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);

  const states = [...new Set(airports.map((a) => a.state))].sort();
  const count = (s) => airports.filter((a) => a.state === s).length;
  const toggle = (list, v) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const nFilters = filters.verdicts.length + filters.sizes.length + (filters.minScore ? 1 : 0);

  return (
    <div className="toolbar" ref={box}>
      <div className="toolbar-row">
        <button className={`tb-btn${focus.length ? " on" : ""}`} onClick={() => setOpen(open === "focus" ? null : "focus")}
                aria-expanded={open === "focus"}>
          <span className="tb-k">Focus</span> {focusLabel(focus, regions)} ▾
        </button>
        <button className={`tb-btn${nFilters ? " on" : ""}`} onClick={() => setOpen(open === "filters" ? null : "filters")}
                aria-expanded={open === "filters"}>
          Filters{nFilters ? ` · ${nFilters}` : ""} ▾
        </button>
        <span className="tb-count">{matches.length} of {inFocus.length} airports</span>
        <button className="tb-btn" onClick={onTable} disabled={!matches.length}>Table</button>
        <button className="tb-btn primary" onClick={onAsk} disabled={!matches.length || matches.length > MAX_ASK}
                title={matches.length > MAX_ASK ? `Narrow to ${MAX_ASK} or fewer airports to ask about them` : "Ask the agent about these airports"}>
          Ask about these
        </button>
      </div>

      {open === "focus" && (
        <div className="tb-pop">
          <div className="tb-label">Region</div>
          <div className="chips">
            <Chip on={!focus.length} onClick={() => setFocus([])}>All US</Chip>
            {Object.entries(regions || {}).map(([name, s]) => (
              <Chip key={name} on={focusLabel(focus, regions) === name} onClick={() => setFocus(s.filter((x) => states.includes(x)))}>{name}</Chip>
            ))}
          </div>
          <div className="tb-label">States (pick one or more)</div>
          <div className="chips states">
            {states.map((s) => (
              <Chip key={s} on={focus.includes(s)} onClick={() => setFocus(toggle(focus, s))} title={`${count(s)} hub airports`}>{s}</Chip>
            ))}
          </div>
          <div className="tb-note">The map, filters, tables and the agent's answers stay inside the focus area.</div>
        </div>
      )}

      {open === "filters" && (
        <div className="tb-pop">
          <div className="tb-label">Verdict</div>
          <div className="chips">
            {VERDICTS.map((v) => (
              <Chip key={v} on={filters.verdicts.includes(v)} onClick={() => setFilters({ ...filters, verdicts: toggle(filters.verdicts, v) })}>{v}</Chip>
            ))}
          </div>
          <div className="tb-label">Airport size (FAA hub class)</div>
          <div className="chips">
            {SIZES.map(([v, l]) => (
              <Chip key={v} on={filters.sizes.includes(v)} onClick={() => setFilters({ ...filters, sizes: toggle(filters.sizes, v) })}>{l}</Chip>
            ))}
          </div>
          <div className="tb-label">Opportunity Score</div>
          <div className="chips">
            {MIN_SCORES.map((s) => (
              <Chip key={s} on={filters.minScore === s} onClick={() => setFilters({ ...filters, minScore: s })}>{s ? `${s}+` : "Any"}</Chip>
            ))}
          </div>
          {nFilters > 0 && <button className="tb-clear" onClick={() => setFilters({ verdicts: [], sizes: [], minScore: 0 })}>Clear filters</button>}
        </div>
      )}
      {!open && children}
    </div>
  );
}
