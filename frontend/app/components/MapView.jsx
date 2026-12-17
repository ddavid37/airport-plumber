"use client";

import * as maplibregl from "maplibre-gl";
import { useEffect, useRef, useState } from "react";
import AgentTools from "./AgentTools";
import PHOTOS from "./airportPhotos.json";

const STYLE = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";
// The bundler can't resolve MapLibre's worker, so it is served from public/ (copied on npm install).
maplibregl.setWorkerUrl("/maplibre-gl-worker.mjs");
// Airports above this Opportunity Score get a pulsing ring.
const PULSE_SCORE = 90;
const RADIUS = ["interpolate", ["linear"], ["sqrt", ["get", "enplanements"]], 0, 4, 6000, 26];
const fmt = (x, d = 0) => (x == null ? "n/a" : Number(x).toLocaleString(undefined, { maximumFractionDigits: d }));

function toGeoJSON(airports, highlight, visible = null, compare = []) {
  return {
    type: "FeatureCollection",
    features: airports.filter((a) => a.lat != null).map((a) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [a.lon, a.lat] },
      properties: { ...a, score: a.opportunity_score ?? -1, highlighted: highlight.includes(a.code),
                    dim: !!visible && !visible.has(a.code), compared: compare.includes(a.code) },
    })),
  };
}

const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
// Formula and source behind each popup line, shown when the line is clicked.
const SRC = {
  taf: ["FAA Terminal Area Forecast", "https://taf.faa.gov"],
  asv: ["FAA AC 150/5060-5 (runway capacity)", "https://www.faa.gov/documentLibrary/media/Advisory_Circular/150_5060_5.pdf"],
  iata: ["IATA, Demand Triggers for Airport Investments", "https://www.iata.org/contentassets/d1d4d535bf1c4ba695f43e9beff8294f/demand-triggers-for-airport-investments.pdf"],
  enpl: ["FAA passenger boardings (enplanements)", "https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger"],
  ontime: ["BTS On-Time Performance", "https://transtats.bts.gov/PREZIP/"],
  t100: ["BTS T-100 Segment", "https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FMG"],
};
const FORMULAS = {
  score: ["Score = 50 × urgency + 30 × terminal pressure + 20 × scale (each 0–1). Urgency = 1 − years to capacity / 15. Terminal pressure: load factor, delays, taxi-out, growth since 2019. Scale: log of boardings.",
    "Our own method; the weights are a stated assumption.", []],
  runway: ["Runway use = commercial operations ÷ annual runway capacity", "Capacity: runway layout mapped to an FAA configuration.", ["taf", "asv"]],
  years: ["Years to capacity = ln(capacity ÷ operations) ÷ ln(1 + CAGR), 0 if already over. CAGR = (ops FY2034 ÷ ops FY2024)^(1/10) − 1",
    "Verdict: Need now if within the 5-year build lead time.", ["iata", "taf"]],
  boardings: ["Passenger boardings in calendar year 2025 (data, no formula)", "", ["enpl"]],
  delays: ["Delays = departures delayed 15+ min ÷ all departures, last 12 months", "", ["ontime"]],
  load: ["Load factor = passengers ÷ seats, last 12 months", "", ["t100"]],
};
function formulaBox(key) {
  const [f, note, srcs] = FORMULAS[key];
  const links = srcs.map((k) => `<a href="${SRC[k][1]}" target="_blank" rel="noopener noreferrer">${SRC[k][0]}</a>`).join(" · ");
  return `<div class="pop-f" hidden><div class="pop-f-eq">${f}</div>${note ? `<div>${note}</div>` : ""}${links ? `<div>Source: ${links}</div>` : ""}</div>`;
}

const VERDICT_CLASS = { "Need now": "now", "Need later": "later", "Not needed": "no" };

function yearsText(y) {
  if (y == null) return "n/a";
  if (typeof y === "string") return esc(y);
  return y === 0 ? "0 (already over)" : `${fmt(y, 1)} years`;
}

// Popup: verdict, score split into its weighted parts, key numbers, and a button
// that asks the agent about this airport.
function popupContent(a, onAsk, compare) {
  const wp = a.weighted_points;
  const bar = wp
    ? `<div class="pop-bar">${["urgency", "terminal", "scale"].map((k) =>
        `<span class="seg ${k}" style="width:${wp[k]}%"></span>`).join("")}</div>
       <div class="pop-parts">urgency ${fmt(wp.urgency, 1)} · terminal ${fmt(wp.terminal, 1)} · scale ${fmt(wp.scale, 1)}</div>`
    : "";
  const rows = [
    ["runway", "Runway use", a.runway_utilization == null ? "n/a" : `${fmt(a.runway_utilization, 2)}× capacity`],
    ["years", "Years to capacity", yearsText(a.years_to_capacity)],
    ["boardings", "Boardings", `${fmt(a.enplanements / 1e6, 1)}M (CY2025)`],
    ["delays", "Delays", a.delay_pct_12m == null ? "n/a" : `${fmt(a.delay_pct_12m, 1)}% (12 mo)`],
    ["load", "Load factor", a.load_factor_12m == null ? "n/a" : `${fmt(a.load_factor_12m * 100, 0)}% (12 mo)`],
  ].map(([key, k, v]) => `<tr class="pop-row"><td>${k} <span class="pop-i">i</span></td><td>${v}</td></tr>
    <tr><td colspan="2">${formulaBox(key)}</td></tr>`).join("");
  const el = document.createElement("div");
  el.className = "pop";
  const ph = PHOTOS[a.code];
  el.innerHTML = `
    ${ph ? `<img class="pop-photo" src="/airports/${esc(a.code)}.jpg" alt="${esc(a.name)}">
      <div class="pop-credit">Photo: <a href="${esc(ph.source)}" target="_blank" rel="noopener noreferrer">${esc(ph.author)}</a>, ${esc(ph.license)}, via Wikimedia Commons</div>` : ""}
    <div class="pop-title"><b>${esc(a.code)}</b> · ${esc(a.name)}</div>
    <div class="pop-sub">${esc(a.city)}, ${esc(a.state)} · ${esc(a.hub)}</div>
    <div class="pop-score"><span class="badge ${VERDICT_CLASS[a.verdict] || "na"}">${esc(a.verdict)}</span>
      <span class="pop-row">Opportunity Score <b>${a.opportunity_score == null ? "n/a" : fmt(a.opportunity_score, 1)}</b> <span class="pop-i">i</span></span></div>
    ${formulaBox("score")}
    ${bar}
    <table class="pop-table">${rows}</table>
    ${a.capacity_caveat ? `<div class="pop-robust warn">⚠ ${esc(a.capacity_caveat)}</div>` : ""}
    <div class="pop-actions">
      <button class="pop-ask">Ask the agent about ${esc(a.code)} →</button>
      <button class="pop-cmp">${compare.has ? "✓ In compare" : "+ Compare"}</button>
    </div>`;
  // Clicking a line opens or closes its formula box (the next .pop-f after it).
  el.querySelectorAll(".pop-row").forEach((row) => row.addEventListener("click", () => {
    const box = row.closest("tr")?.nextElementSibling?.querySelector(".pop-f") || el.querySelector(".pop-score + .pop-f");
    box.hidden = !box.hidden;
  }));
  el.querySelector(".pop-ask").addEventListener("click", () => onAsk(a.code));
  el.querySelector(".pop-cmp").addEventListener("click", (e) => {
    const on = compare.toggle(a.code);
    e.currentTarget.textContent = on ? "✓ In compare" : "+ Compare";
  });
  return el;
}

export default function MapView({ airports, loading, highlight, onAsk, visible, compare = [], onCompare, fit }) {
  const container = useRef(null);
  const map = useRef(null);
  const byCode = useRef({});
  const askRef = useRef(onAsk);
  const [ready, setReady] = useState(false);
  byCode.current = Object.fromEntries(airports.map((a) => [a.code, a]));
  askRef.current = onAsk;
  const cmpRef = useRef({ compare, onCompare });
  cmpRef.current = { compare, onCompare };

  useEffect(() => {
    // Map data credits are a licence condition (OpenStreetMap ODbL, CARTO): kept, but folded into a small ⓘ button.
    const m = new maplibregl.Map({ container: container.current, style: STYLE, center: [-100, 42], zoom: 3,
                                   attributionControl: { compact: true } });
    m.once("load", () => container.current?.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"));
    m.addControl(new maplibregl.NavigationControl(), "bottom-right");
    m.on("load", () => {
      m.addSource("airports", { type: "geojson", data: toGeoJSON([], []) });
      m.addLayer({
        id: "pulse", type: "circle", source: "airports", filter: ["all", [">", ["get", "score"], PULSE_SCORE], ["!", ["get", "dim"]]],
        paint: { "circle-radius": RADIUS, "circle-color": "#b5ec6e", "circle-opacity": 0 },
      });
      m.addLayer({
        id: "airports", type: "circle", source: "airports",
        paint: {
          "circle-radius": 0,  // grows to RADIUS once the data arrives (see below)
          "circle-radius-transition": { duration: 900, delay: 0 },
          "circle-color": ["case", ["<", ["get", "score"], 0], "#9ca3af",
            ["interpolate", ["linear"], ["get", "score"],
              0, "#1e3a8a", 25, "#1f6fa8", 50, "#1f9e89", 75, "#4cc26a", 100, "#b5ec6e"]],
          "circle-opacity": ["case", ["get", "dim"], 0.12, 0.85],
          "circle-opacity-transition": { duration: 400 },
          "circle-stroke-opacity": ["case", ["get", "dim"], 0.2, 1],
          "circle-stroke-color": ["case", ["get", "highlighted"], "#f97316", ["get", "compared"], "#123a5c", "#ffffff"],
          "circle-stroke-width": ["case", ["get", "highlighted"], 3, ["get", "compared"], 3, 1],
        },
      });
      m.on("click", "airports", (e) => {
        const a = byCode.current[e.features[0].properties.code];
        const popup = new maplibregl.Popup({ maxWidth: "320px" }).setLngLat(e.lngLat);
        const cmp = {
          has: cmpRef.current.compare.includes(a.code),
          toggle: (code) => cmpRef.current.onCompare?.(code),
        };
        popup.setDOMContent(popupContent(a, (code) => { popup.remove(); askRef.current?.(code); }, cmp)).addTo(m);
      });
      m.on("mouseenter", "airports", () => (m.getCanvas().style.cursor = "pointer"));
      m.on("mouseleave", "airports", () => (m.getCanvas().style.cursor = ""));
      map.current = m;
      setReady(true);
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
    const reset = () => m.flyTo({ center: [-100, 42], zoom: 3, duration: 900 });
    // A table row or a focus-card line: fly to that airport and open its popup.
    const flyTo = (e) => {
      const a = byCode.current[e.detail];
      if (!a || a.lat == null) return;
      // With the table open, land the airport in the visible part above it.
      const drawer = document.querySelector(".drawer")?.offsetHeight || 0;
      m.flyTo({ center: [a.lon, a.lat], zoom: Math.max(m.getZoom(), 7), duration: 900, offset: [0, -drawer / 2] });
      m.once("moveend", () => m.fire("click", { lngLat: { lng: a.lon, lat: a.lat }, point: m.project([a.lon, a.lat]),
                                                features: [{ properties: { code: a.code } }] }));
    };
    window.addEventListener("ap:reset-map", reset);
    window.addEventListener("ap:fly", flyTo);
    return () => {
      window.removeEventListener("ap:reset-map", reset);
      window.removeEventListener("ap:fly", flyTo);
      cancelAnimationFrame(frame);
      m.remove();
    };
  }, []);

  useEffect(() => {
    const update = () => {
      const m = map.current;
      const src = m?.getSource("airports");
      if (!src) return;
      src.setData(toGeoJSON(airports, highlight, visible, compare));
      if (airports.length) m.setPaintProperty("airports", "circle-radius", RADIUS);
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

  // Focus area and filters dim the other airports; compared airports get a dark ring.
  useEffect(() => {
    map.current?.getSource("airports")?.setData(toGeoJSON(airports, highlight, visible, compare));
  }, [visible, compare]); // eslint-disable-line react-hooks/exhaustive-deps

  // A new focus area: fit the map to its airports (or back to the whole US).
  useEffect(() => {
    const m = map.current;
    if (!m || !fit) return;
    const pts = fit.codes.map((c) => byCode.current[c]).filter((a) => a?.lat != null);
    if (!pts.length) return void m.flyTo({ center: [-100, 42], zoom: 3, duration: 900 });
    const b = new maplibregl.LngLatBounds();
    pts.forEach((a) => b.extend([a.lon, a.lat]));
    m.fitBounds(b, { padding: { top: 120, bottom: 80, left: 80, right: 80 }, maxZoom: 7, duration: 900 });
  }, [fit?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="map-wrap">
      {!(ready && !loading) && <div className="skeleton"><div className="map-loading"><span className="spinner" />Loading airports…</div></div>}
      <div ref={container} className={`map${ready && !loading ? " in" : ""}`} />
      <div className="legend">
        <b>Opportunity Score</b>
        <div className="bar" />
        <div className="row"><span>0</span><span>50</span><span>100</span></div>
        <div>Size: passenger boardings (CY2025). Grey: insufficient data. Orange ring: in the last answer. Pulsing: score above {PULSE_SCORE}.</div>
        <AgentTools />
      </div>
    </div>
  );
}
