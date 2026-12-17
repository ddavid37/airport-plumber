"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import Chat from "./components/Chat";
import Rail from "./components/Rail";
import MapToolbar, { focusLabel } from "./components/MapToolbar";
import FocusCard from "./components/FocusCard";
import CompareTray, { MAX_COMPARE } from "./components/CompareTray";
import TableDrawer from "./components/TableDrawer";
import FlowView from "./components/FlowView";
import HistoryPanel from "./components/HistoryPanel";
import { useAuth } from "./lib/auth";
import { airportTable, compareTable } from "./lib/tables";

// MapLibre needs the browser (WebGL), so skip server rendering for the map.
// The skeleton holds the map's place while the map code loads, so the layout never jumps.
const MapView = dynamic(() => import("./components/MapView"), {
  ssr: false, loading: () => <div className="map-wrap"><div className="skeleton"><div className="map-loading"><span className="spinner" />Loading map…</div></div></div>,
});

export default function Home() {
  const [data, setData] = useState(null);
  const [highlight, setHighlight] = useState([]);
  const [ask, setAsk] = useState(null);
  const [chatOpen, setChatOpen] = useState(true);
  const [chatW, setChatW] = useState(420);
  const [dragging, setDragging] = useState(false);
  const [focus, setFocus] = useState([]);  // state codes; empty = all US
  const [filters, setFilters] = useState({ verdicts: [], sizes: [], minScore: 0 });
  const [compare, setCompare] = useState([]);
  const [table, setTable] = useState(null);
  const [flow, setFlow] = useState(null);
  const auth = useAuth();
  const [historyOpen, setHistoryOpen] = useState(false);
  const [load, setLoad] = useState(null);      // a saved conversation to show in the chat
  const [currentConv, setCurrentConv] = useState(null);
  const [fitKey, setFitKey] = useState(0);

  const airports = data?.airports || [];
  const known = useMemo(() => new Set(airports.map((a) => a.code)), [airports]);
  const inFocus = useMemo(() => (focus.length ? airports.filter((a) => focus.includes(a.state)) : airports), [airports, focus]);
  const matches = useMemo(() => inFocus.filter((a) =>
    (!filters.verdicts.length || filters.verdicts.includes(a.verdict)) &&
    (!filters.sizes.length || filters.sizes.includes(a.hub)) &&
    (!filters.minScore || (a.opportunity_score ?? -1) >= filters.minScore)), [inFocus, filters]);
  const visible = useMemo(() => (matches.length === airports.length ? null : new Set(matches.map((a) => a.code))), [matches, airports]);
  const focusName = focusLabel(focus, data?.regions);
  const source = data ? `Source: data snapshot of ${data.generated_at?.slice(0, 10)} (FAA TAF, FAA boardings, BTS). Click a row to see it on the map.` : "";

  function changeFocus(states) {
    setFocus(states);
    setFitKey((k) => k + 1);
  }
  const askAgent = (text) => { setChatOpen(true); setAsk({ text, at: Date.now() }); };
  const toggleCompare = (code) => {
    const on = !compare.includes(code);
    setCompare((c) => (c.includes(code) ? c.filter((x) => x !== code) : c.length >= MAX_COMPARE ? c : [...c, code]));
    return on && compare.length < MAX_COMPARE;
  };
  const byScore = (list) => [...list].sort((a, b) => (b.opportunity_score ?? -1) - (a.opportunity_score ?? -1));

  // Remember the chat width the user picked.
  useEffect(() => { const w = Number(localStorage.getItem("ap:chat-w")); if (w) setChatW(w); }, []);

  function startDrag(e) {
    e.preventDefault();
    setDragging(true);
    const move = (ev) => setChatW(Math.min(Math.max(window.innerWidth - ev.clientX, 320), Math.min(760, window.innerWidth - 360)));
    const up = () => {
      setDragging(false);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      setChatW((w) => { localStorage.setItem("ap:chat-w", String(w)); return w; });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  useEffect(() => {
    fetch("/api/airports").then((r) => r.json()).then(setData).catch(() => setData({ airports: [], error: true }));
  }, []);

  return (
    <main className={`app${chatOpen ? "" : " chat-closed"}${dragging ? " dragging" : ""}`} style={{ "--chat-w": `${chatW}px` }}>
      <Rail chatOpen={chatOpen} onChat={() => setChatOpen(!chatOpen)} auth={auth}
            historyOpen={historyOpen} onHistory={() => setHistoryOpen(!historyOpen)} />
      <div className="map-col">
        <MapView airports={airports} loading={data === null} highlight={highlight} visible={visible}
                 compare={compare} onCompare={toggleCompare} fit={{ key: fitKey, codes: inFocus.length === airports.length ? [] : inFocus.map((a) => a.code) }}
                 onAsk={(code) => askAgent(`Explain ${code}'s score and what drives it.`)} />
        {airports.length > 0 && (
          <>
            <MapToolbar airports={airports} regions={data.regions} focus={focus} setFocus={changeFocus}
                        filters={filters} setFilters={setFilters} matches={matches} inFocus={inFocus}
                        onTable={() => setTable(airportTable(`${focusName} · ${matches.length} airports`, byScore(matches), source))}
                        onAsk={() => askAgent(`Which of these airports are the strongest candidates for expansion, and why? ${byScore(matches).map((a) => a.code).join(", ")}`)}>
              <FocusCard focus={focus} regions={data.regions} inFocus={inFocus} asOf={data.generated_at} onClear={() => changeFocus([])} />
            </MapToolbar>
            <CompareTray codes={compare} onRemove={toggleCompare} onClear={() => setCompare([])}
                         onOpen={() => setTable(compareTable(compare.map((c) => airports.find((a) => a.code === c)), source.replace(" Click a row to see it on the map.", "")))}
                         onAsk={() => askAgent(`Compare ${compare.join(", ")}.`)} />
            {historyOpen && auth.me?.can_save && (
              <HistoryPanel current={currentConv} onClose={() => setHistoryOpen(false)}
                            onOpen={(c) => { setLoad({ ...c, at: Date.now() }); setCurrentConv(c.id); setChatOpen(true); }}
                            onNew={() => { setLoad({ id: null, messages: [], at: Date.now() }); setCurrentConv(null); }} />
            )}
            {flow && <FlowView key={flow.question + flow.flow?.ms} m={flow} onClose={() => setFlow(null)} />}
            {table && <TableDrawer key={table.title + table.rows.length} table={table} known={known} onClose={() => setTable(null)}
                                     canExport={!auth.enabled || !!auth.me?.can_save} />}
          </>
        )}
      </div>
      <Chat coverage={data?.coverage} ask={ask} onMap={(m) => setHighlight(m?.highlight || [])}
            onCollapse={() => setChatOpen(false)} focus={focus} focusName={focusName}
            onTable={(t) => setTable(t)} onFlow={(m) => setFlow(m)} load={load} onConversation={setCurrentConv} />
      {chatOpen && (
        <div className="chat-resize" style={{ right: chatW - 4 }} onPointerDown={startDrag}
             onDoubleClick={() => { setChatW(420); localStorage.removeItem("ap:chat-w"); }}
             role="separator" aria-orientation="vertical" aria-label="Drag to resize the chat" title="Drag to resize (double-click to reset)" />
      )}
      {!chatOpen && (
        <button className="chat-open" onClick={() => setChatOpen(true)} aria-label="Show the chat">
          <span aria-hidden="true">‹</span> Ask the agent
        </button>
      )}
    </main>
  );
}
