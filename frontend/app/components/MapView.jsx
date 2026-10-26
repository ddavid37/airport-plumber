"use client";

import * as maplibregl from "maplibre-gl";
import { useEffect, useRef } from "react";

const STYLE = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";
// The bundler can't resolve MapLibre's worker, so it is served from public/ (copied on npm install).
maplibregl.setWorkerUrl("/maplibre-gl-worker.mjs");
const fmt = (x, d = 0) => (x == null ? "n/a" : Number(x).toLocaleString(undefined, { maximumFractionDigits: d }));

function toGeoJSON(airports, highlight) {
  return {
    type: "FeatureCollection",
    features: airports.filter((a) => a.lat != null).map((a) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [a.lon, a.lat] },
      properties: { ...a, score: a.opportunity_score ?? -1, highlighted: highlight.includes(a.code) },
    })),
  };
}

function popupHtml(p) {
  return `<b>${p.code}</b> ${p.name}<br>${p.city}, ${p.state} · ${p.hub}<br>` +
    `<b>${p.verdict}</b> · Opportunity Score ${p.opportunity_score === "null" ? "n/a" : fmt(p.opportunity_score, 1)}<br>` +
    `Runway utilization: ${fmt(p.runway_utilization, 2)} · Years to capacity: ${p.years_to_capacity === "null" ? "n/a" : p.years_to_capacity}<br>` +
    `Boardings CY2025: ${fmt(p.enplanements)}<br>` +
    `Delays (12m): ${fmt(p.delay_pct_12m, 1)}% · Load factor: ${fmt(p.load_factor_12m * 100, 1)}%`;
}

export default function MapView({ airports, highlight }) {
  const container = useRef(null);
  const map = useRef(null);

  useEffect(() => {
    const m = new maplibregl.Map({ container: container.current, style: STYLE, center: [-100, 42], zoom: 3 });
    m.addControl(new maplibregl.NavigationControl(), "top-left");
    m.on("load", () => {
      m.addSource("airports", { type: "geojson", data: toGeoJSON([], []) });
      m.addLayer({
        id: "airports", type: "circle", source: "airports",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "enplanements"]], 0, 4, 6000, 26],
          "circle-color": ["case", ["<", ["get", "score"], 0], "#9ca3af",
            ["interpolate", ["linear"], ["get", "score"], 0, "#fde68a", 50, "#f97316", 100, "#b91c1c"]],
          "circle-opacity": 0.85,
          "circle-stroke-color": ["case", ["get", "highlighted"], "#1d4ed8", "#ffffff"],
          "circle-stroke-width": ["case", ["get", "highlighted"], 3, 1],
        },
      });
      m.on("click", "airports", (e) => {
        new maplibregl.Popup().setLngLat(e.lngLat).setHTML(popupHtml(e.features[0].properties)).addTo(m);
      });
      m.on("mouseenter", "airports", () => (m.getCanvas().style.cursor = "pointer"));
      m.on("mouseleave", "airports", () => (m.getCanvas().style.cursor = ""));
      map.current = m;
    });
    return () => m.remove();
  }, []);

  useEffect(() => {
    const update = () => {
      const m = map.current;
      if (!m) return;
      m.getSource("airports").setData(toGeoJSON(airports, highlight));
      const pts = airports.filter((a) => highlight.includes(a.code) && a.lat != null);
      if (pts.length === 1) m.flyTo({ center: [pts[0].lon, pts[0].lat], zoom: 8 });
      else if (pts.length > 1) {
        const b = new maplibregl.LngLatBounds();
        pts.forEach((a) => b.extend([a.lon, a.lat]));
        m.fitBounds(b, { padding: 80, maxZoom: 8 });
      }
    };
    if (map.current) update();
    else {
      const t = setInterval(() => { if (map.current) { clearInterval(t); update(); } }, 100);
      return () => clearInterval(t);
    }
  }, [airports, highlight]);

  return (
    <div className="map-wrap">
      <div ref={container} className="map" />
      <div className="legend">
        <b>Opportunity Score</b>
        <div className="bar" />
        <div className="row"><span>0</span><span>50</span><span>100</span></div>
        <div>Size: passenger boardings (CY2025). Grey: insufficient data. Blue ring: in the last answer.</div>
      </div>
    </div>
  );
}
