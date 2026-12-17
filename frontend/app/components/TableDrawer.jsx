"use client";

import { useMemo, useState } from "react";
import { rowCode, toCSV } from "../lib/tables";

const fly = (code) => window.dispatchEvent(new CustomEvent("ap:fly", { detail: code }));

// Numbers (including "85.6", "18%", "1.39×", "2,562") sort as numbers, the rest as text; blanks go last.
const NUMBER = /^-?[\d,]*\.?\d+\s*[%M×x]?$/;
const asNumber = (v) => (typeof v === "number" ? v : NUMBER.test(String(v).trim()) ? parseFloat(String(v).replace(/,/g, "")) : null);
const blank = (v) => v == null || v === "" || v === "n/a";
function compare(a, b, dir) {
  if (blank(a) || blank(b)) return blank(a) - blank(b);
  const x = asNumber(a), y = asNumber(b);
  return dir * (x != null && y != null ? x - y : String(a).localeCompare(String(b)));
}

// A sortable table over the map: click a header to sort, a row to fly to its airport, export as CSV.
export default function TableDrawer({ table, known, onClose, canExport = true }) {
  const [sort, setSort] = useState(null); // [column index, 1 | -1]
  const rows = useMemo(() => {
    if (!sort) return table.rows;
    const [i, dir] = sort;
    return [...table.rows].sort((a, b) => compare(a[i], b[i], dir));
  }, [table, sort]);

  function download() {
    const url = URL.createObjectURL(new Blob([toCSV(table)], { type: "text/csv" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: `${table.title.replace(/[^\w-]+/g, "_")}.csv` });
    link.click();
    URL.revokeObjectURL(url);
  }

  const sortable = table.sortable !== false;
  return (
    <div className="drawer" role="dialog" aria-label={table.title}>
      <div className="drawer-head">
        <b>{table.title}</b>
        <span className="drawer-count">{table.rows.length} rows</span>
        <span className="drawer-spacer" />
        <button onClick={download} disabled={!canExport} title={canExport ? undefined : "Sign in to export"}>Export CSV</button>
        <button onClick={onClose} aria-label="Close the table">✕</button>
      </div>
      <div className="drawer-body">
        <table>
          <thead>
            <tr>
              {table.columns.map((c, i) => (
                <th key={i} onClick={sortable ? () => setSort(sort?.[0] === i ? [i, -sort[1]] : [i, -1]) : undefined}
                    className={sortable ? "sortable" : undefined}>
                  {c}{sort?.[0] === i ? (sort[1] < 0 ? " ▾" : " ▴") : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const code = sortable ? rowCode(r, known) : null;
              return (
                <tr key={i} className={code ? "link" : undefined} onClick={code ? () => fly(code) : undefined}
                    title={code ? `Show ${code} on the map` : undefined}>
                  {r.map((c, j) => <td key={j}>{c ?? "n/a"}</td>)}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {table.source && <div className="drawer-source">{table.source}</div>}
    </div>
  );
}
