"use client";

import { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import Chat from "./components/Chat";

// MapLibre needs the browser (WebGL), so skip server rendering for the map.
const MapView = dynamic(() => import("./components/MapView"), { ssr: false });

export default function Home() {
  const [data, setData] = useState(null);
  const [highlight, setHighlight] = useState([]);

  useEffect(() => {
    fetch("/api/airports").then((r) => r.json()).then(setData).catch(() => setData({ airports: [], error: true }));
  }, []);

  return (
    <main className="app">
      <MapView airports={data?.airports || []} highlight={highlight} />
      <Chat coverage={data?.coverage} onMap={(m) => setHighlight(m?.highlight || [])} />
    </main>
  );
}
