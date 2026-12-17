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

  useEffect(() => {
    fetch("/api/airports").then((r) => r.json()).then(setData).catch(() => setData({ airports: [], error: true }));
  }, []);

  return (
    <main className={`app${chatOpen ? "" : " chat-closed"}`}>
      <Rail chatOpen={chatOpen} onChat={() => setChatOpen(!chatOpen)} />
      <MapView airports={data?.airports || []} loading={data === null} highlight={highlight}
               onAsk={(code) => { setChatOpen(true); setAsk({ text: `Explain ${code}'s score and what drives it.`, at: Date.now() }); }} />
      <Chat coverage={data?.coverage} ask={ask} onMap={(m) => setHighlight(m?.highlight || [])}
            onCollapse={() => setChatOpen(false)} />
      {!chatOpen && (
        <button className="chat-open" onClick={() => setChatOpen(true)} aria-label="Show the chat">
          <span aria-hidden="true">‹</span> Ask the agent
        </button>
      )}
    </main>
  );
}
