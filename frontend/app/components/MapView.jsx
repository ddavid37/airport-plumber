"use client";

import * as maplibregl from "maplibre-gl";
import { useEffect, useRef } from "react";

const STYLE = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";
// The bundler can't resolve MapLibre's worker, so it is served from public/ (copied on npm install).
maplibregl.setWorkerUrl("/maplibre-gl-worker.mjs");
// Airports above this Opportunity Score get a pulsing ring.
const PULSE_SCORE = 90;
const RADIUS = ["interpolate", ["linear"], ["sqrt", ["get", "enplanements"]], 0, 4, 6000, 26];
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

const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const VERDICT_CLASS = { "Need now": "now", "Need later": "later", "Not needed": "no" };

function yearsText(y) {
  if (y == null) return "n/a";
  if (typeof y === "string") return esc(y);
  return y === 0 ? "0 (already over)" : `${fmt(y, 1)} years`;
}

// Popup: verdict, score split into its weighted parts, key numbers, and a button
// that asks the agent about this airport.
function popupContent(a, onAsk) {
  const wp = a.weighted_points;
  const bar = wp
    ? `<div class="pop-bar">${["urgency", "terminal", "scale"].map((k) =>
        `<span class="seg ${k}" style="width:${wp[k]}%"></span>`).join("")}</div>
       <div class="pop-parts">urgency ${fmt(wp.urgency, 1)} · terminal ${fmt(wp.terminal, 1)} · scale ${fmt(wp.scale, 1)}</div>`
    : "";
  const rows = [
    ["Runway use", a.runway_utilization == null ? "n/a" : `${fmt(a.runway_utilization, 2)}× capacity`],
    ["Years to capacity", yearsText(a.years_to_capacity)],
    ["Boardings", `${fmt(a.enplanements / 1e6, 1)}M (CY2025)`],
    ["Delays", a.delay_pct_12m == null ? "n/a" : `${fmt(a.delay_pct_12m, 1)}% (12 mo)`],
    ["Load factor", a.load_factor_12m == null ? "n/a" : `${fmt(a.load_factor_12m * 100, 0)}% (12 mo)`],
    ["Top airline", a.top_airline_share_12m == null ? "n/a"
      : `${esc((a.top_airline_note || "").match(/Top airline: (\w+)/)?.[1] || "")} ${fmt(a.top_airline_share_12m * 100, 0)}% of flights`],
  ].map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("");
  const el = document.createElement("div");
  el.className = "pop";
  el.innerHTML = `
    <div class="pop-title"><b>${esc(a.code)}</b> · ${esc(a.name)}</div>
    <div class="pop-sub">${esc(a.city)}, ${esc(a.state)} · ${esc(a.hub)}</div>
    <div class="pop-score"><span class="badge ${VERDICT_CLASS[a.verdict] || "na"}">${esc(a.verdict)}</span>
      Opportunity Score <b>${a.opportunity_score == null ? "n/a" : fmt(a.opportunity_score, 1)}</b></div>
    ${bar}
    <table class="pop-table">${rows}</table>
    <div class="pop-robust ${a.verdict_robust === false ? "warn" : ""}">${
      a.verdict_robust == null ? "" : a.verdict_robust ? "✓ Verdict holds under the alternative capacity estimate"
        : `⚠ Depends on the capacity estimate (${esc(a.verdict_with_heavy_mix_capacity)} with heavy-mix capacity)`}</div>
    ${a.capacity_caveat ? `<div class="pop-robust warn">⚠ ${esc(a.capacity_caveat)}</div>` : ""}
    <div class="pop-note">Runway capacity is an estimate (low confidence).</div>
    <button class="pop-ask">Ask the agent about ${esc(a.code)} →</button>`;
  el.querySelector(".pop-ask").addEventListener("click", () => onAsk(a.code));
  return el;
}

export default function MapView({ airports, highlight, onAsk }) {
  const container = useRef(null);
  const map = useRef(null);
  const byCode = useRef({});
  const askRef = useRef(onAsk);
  byCode.current = Object.fromEntries(airports.map((a) => [a.code, a]));
  askRef.current = onAsk;

  useEffect(() => {
    const m = new maplibregl.Map({ container: container.current, style: STYLE, center: [-100, 42], zoom: 3 });
    m.addControl(new maplibregl.NavigationControl(), "top-left");
    m.on("load", () => {
      m.addSource("airports", { type: "geojson", data: toGeoJSON([], []) });
      m.addLayer({
        id: "pulse", type: "circle", source: "airports", filter: [">", ["get", "score"], PULSE_SCORE],
        paint: { "circle-radius": RADIUS, "circle-color": "#b91c1c", "circle-opacity": 0 },
      });
      m.addLayer({
        id: "airports", type: "circle", source: "airports",
        paint: {
          "circle-radius": RADIUS,
          "circle-color": ["case", ["<", ["get", "score"], 0], "#9ca3af",
            ["interpolate", ["linear"], ["get", "score"], 0, "#fde68a", 50, "#f97316", 100, "#b91c1c"]],
          "circle-opacity": 0.85,
          "circle-stroke-color": ["case", ["get", "highlighted"], "#1d4ed8", "#ffffff"],
          "circle-stroke-width": ["case", ["get", "highlighted"], 3, 1],
        },
      });
      m.on("click", "airports", (e) => {
        const a = byCode.current[e.features[0].properties.code];
        const popup = new maplibregl.Popup({ maxWidth: "320px" }).setLngLat(e.lngLat);
        popup.setDOMContent(popupContent(a, (code) => { popup.remove(); askRef.current?.(code); })).addTo(m);
      });
      m.on("mouseenter", "airports", () => (m.getCanvas().style.cursor = "pointer"));
      m.on("mouseleave", "airports", () => (m.getCanvas().style.cursor = ""));
      map.current = m;
      // Pulse: the ring grows and fades every 1.5 s.
      const tick = (t) => {
        if (!m.getLayer("pulse")) return;
        const phase = (t % 1500) / 1500;
        m.setPaintProperty("pulse", "circle-radius", ["+", RADIUS, 14 * phase]);
        m.setPaintProperty("pulse", "circle-opacity", 0.45 * (1 - phase));
        frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    });
    let frame;
    return () => { cancelAnimationFrame(frame); m.remove(); };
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
        <div>Size: passenger boardings (CY2025). Grey: insufficient data. Blue ring: in the last answer. Pulsing: score above {PULSE_SCORE}.</div>
      </div>
    </div>
  );
}
