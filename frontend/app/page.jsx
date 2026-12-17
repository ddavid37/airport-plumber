"use client";

import { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import Chat from "./components/Chat";
import Rail from "./components/Rail";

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
      <Rail chatOpen={chatOpen} onChat={() => setChatOpen(!chatOpen)} />
      <MapView airports={data?.airports || []} loading={data === null} highlight={highlight}
               onAsk={(code) => { setChatOpen(true); setAsk({ text: `Explain ${code}'s score and what drives it.`, at: Date.now() }); }} />
      <Chat coverage={data?.coverage} ask={ask} onMap={(m) => setHighlight(m?.highlight || [])}
            onCollapse={() => setChatOpen(false)} />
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
