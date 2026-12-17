// Shared helpers for the table drawer: airport columns, markdown tables, CSV.

const num = (x, d = 0) => (x == null ? null : Number(Number(x).toFixed(d)));

// One row per airport. Every value comes straight from /api/airports (the data snapshot).
export const AIRPORT_COLUMNS = [
  ["Code", (a) => a.code],
  ["Airport", (a) => a.name],
  ["State", (a) => a.state],
  ["Size", (a) => a.hub],
  ["Verdict", (a) => a.verdict],
  ["Score", (a) => num(a.opportunity_score, 1)],
  ["Runway use (× capacity)", (a) => num(a.runway_utilization, 2)],
  ["Years to capacity", (a) => (a.years_to_capacity === 0 ? "0 (already over)"
    : typeof a.years_to_capacity === "number" ? num(a.years_to_capacity, 1) : a.years_to_capacity ?? null)],
  ["Boardings 2025 (M)", (a) => num(a.enplanements / 1e6, 2)],
  ["Delays 12 mo (%)", (a) => num(a.delay_pct_12m, 1)],
  ["Load factor 12 mo (%)", (a) => (a.load_factor_12m == null ? null : num(a.load_factor_12m * 100, 0))],
];

export function airportTable(title, airports, source) {
  return {
    title,
    source,
    columns: AIRPORT_COLUMNS.map(([h]) => h),
    rows: airports.map((a) => AIRPORT_COLUMNS.map(([, f]) => f(a))),
    codes: airports.map((a) => a.code),
  };
}

// Side by side: one column per airport, one row per metric.
export function compareTable(airports, source) {
  const metrics = AIRPORT_COLUMNS.slice(1);
  return {
    title: `Compare ${airports.map((a) => a.code).join(", ")}`,
    source,
    columns: ["Metric", ...airports.map((a) => a.code)],
    rows: metrics.map(([h, f]) => [h, ...airports.map(f)]),
    sortable: false,
  };
}

const clean = (c) => c.replace(/\*\*|__|`/g, "").trim();

// A GitHub-style markdown table (the slice of an answer that holds it) to columns and rows.
export function parseMarkdownTable(md) {
  const lines = md.split("\n").map((l) => l.trim()).filter((l) => l.startsWith("|"));
  const cells = (l) => l.replace(/^\||\|$/g, "").split("|").map(clean);
  const body = lines.filter((l, i) => i !== 1 || !/^\|?\s*:?-{2,}/.test(l));
  if (body.length < 2) return null;
  return { columns: cells(body[0]), rows: body.slice(1).map(cells) };
}

// The airport a table row is about: the first known 3-letter code in its cells.
export function rowCode(row, known) {
  for (const c of row) {
    for (const m of String(c ?? "").matchAll(/\b[A-Z]{3}\b/g)) if (known.has(m[0])) return m[0];
  }
  return null;
}

export function toCSV({ columns, rows }) {
  const q = (v) => {
    const s = v == null ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [columns, ...rows].map((r) => r.map(q).join(",")).join("\n");
}
