"use client";

import { useLayoutEffect, useRef, useState } from "react";

// "How this answer was made": every step of one answer, marked deterministic or probabilistic.
// Built only from what the API returned for that answer (tool calls, model, checks), nothing estimated.

const argText = (args) => Object.entries(args || {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ");

export function flowSteps(m) {
  const f = m.flow || {};
  const tools = m.tools || [];
  const steps = [];
  steps.push({ kind: "det", title: "Your question", text: "Input limits in code before anything else runs.",
    facts: ["Up to 2,000 characters (checked by the API)", "Usage limit per visitor and per day"] });
  steps.push({ kind: "mix", title: "Prompt Shields (Azure AI Content Safety)",
    text: "A machine-learning classifier looks for prompt injection. The rule applied to its verdict is fixed: flagged means refused.",
    facts: [`Result: ${f.prompt_shields || "n/a"}`] });
  steps.push({ kind: "det", title: "Focus area", text: "Only state codes that exist in the data pass; they are added as a note to the question.",
    facts: [f.focus_states?.length ? `states=${JSON.stringify(f.focus_states)}` : "None set: all 144 hub airports"] });
  if (m.blocked_by) return steps;
  if (!tools.length) {
    steps.push({ kind: "prob", title: "Model decides: answer without tools", text: "The language model chose not to call a tool.", facts: [] });
  }
  tools.forEach((t, i) => {
    steps.push({ kind: "prob", title: `Model picks a tool${tools.length > 1 ? ` (${i + 1} of ${tools.length})` : ""}`,
      text: "The language model chooses which tool to call and with what arguments.",
      facts: [`${t.name}(${argText(t.args)})`] });
    steps.push({ kind: "det", title: `Typed check, then ${t.name} runs`,
      text: "Arguments must match the tool's schema. The tool is plain Python over the data snapshot: the same input always gives the same numbers, each with its source and date.",
      facts: [t.error ? `Rejected: ${t.error}` : "Passed the schema check and returned sourced data"], error: !!t.error });
  });
  steps.push({ kind: "prob", title: "Model writes the answer",
    text: "The language model explains the tool results in words. It is told never to calculate.",
    facts: [`Model: ${m.model || "n/a"}${m.fallbacks?.length ? ` (after: ${m.fallbacks.map((x) => x.provider).join(", ")})` : ""}`,
            `Temperature ${f.temperature ?? 0}, at most ${f.max_tool_rounds ?? 6} tool rounds`] });
  steps.push({ kind: "det", title: "Number check", text: "Every number in the answer is compared with the tool results. Any that don't match are flagged under the answer.",
    facts: [`${f.numbers_checked ?? 0} numbers checked`, m.unverified?.length ? `Flagged: ${m.unverified.join(", ")}` : "All matched the tool results"],
    error: !!m.unverified?.length });
  if (f.disclaimer_added) {
    steps.push({ kind: "det", title: "Screening, not advice", text: "An investment question triggers a fixed rule: the answer states it is screening, not investment advice.", facts: [] });
  }
  steps.push({ kind: "det", title: "Map", text: "The airports to highlight come from the last tool's result, not from the model's text.",
    facts: [m.highlight?.length ? `Highlighted: ${m.highlight.join(", ")}` : "No airports highlighted"] });
  return steps;
}

const KIND = {
  det: ["Deterministic", "Same input, same output: code, schemas, data"],
  prob: ["Probabilistic", "Language model: constrained, then checked"],
  mix: ["Model + fixed rule", "A classifier's verdict, applied by a fixed rule"],
};
const ICON = { det: "⚙", prob: "≈", mix: "◐" };
// Lanes: the model on the left, the engineered system on the right; a classifier step spans both.
const LANE = { prob: "1", det: "2", mix: "1 / span 2" };

// Arrows between consecutive steps, drawn from the laid-out boxes.
function useArrows(box, deps) {
  const [paths, setPaths] = useState([]);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const draw = () => {
      const o = el.getBoundingClientRect();
      const nodes = [...el.querySelectorAll(".fc-node")].map((n) => n.getBoundingClientRect());
      setPaths(nodes.slice(1).map((b, i) => {
        const a = nodes[i];
        const x1 = a.left + a.width / 2 - o.left, y1 = a.bottom - o.top;
        const x2 = b.left + b.width / 2 - o.left, y2 = b.top - o.top;
        const my = (y1 + y2) / 2;
        return { d: `M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2 - 2}`, cross: Math.abs(x1 - x2) > 4 };
      }));
    };
    draw();
    // Again once the boxes have finished sliding in.
    const later = setTimeout(draw, 1500);
    const ro = new ResizeObserver(draw);
    ro.observe(el);
    return () => { clearTimeout(later); ro.disconnect(); };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return paths;
}

export default function FlowView({ m, onClose }) {
  const steps = flowSteps(m);
  const det = steps.filter((s) => s.kind === "det").length;
  const prob = steps.length - det;
  const box = useRef(null);
  const [open, setOpen] = useState(null);
  const arrows = useArrows(box, [open]);
  return (
    <div className="flow" role="dialog" aria-label="How this answer was made">
      <div className="flow-head">
        <div>
          <b>How this answer was made</b>
          <div className="flow-q">“{m.question}”</div>
        </div>
        <button onClick={onClose} aria-label="Close">✕</button>
      </div>
      <div className="flow-thesis">
        The model is probabilistic. The system around it is engineered to be deterministic: typed inputs,
        math in plain code, sourced data, and checks on every output.
      </div>
      <div className="flow-split" aria-label={`${det} deterministic steps, ${prob} model-based steps`}>
        <span className="det" style={{ flex: det }}>{det} deterministic</span>
        <span className="prob" style={{ flex: prob }}>{prob} model-based</span>
      </div>
      <div className="fc-scroll">
        <div className="fc-lanes">
          <div className="fc-lane prob"><span>≈</span> AI model <small>probabilistic</small></div>
          <div className="fc-lane det"><span>⚙</span> Engineered system <small>deterministic</small></div>
        </div>
        <div className="fc" ref={box}>
          <svg className="fc-arrows" aria-hidden="true">
            <defs>
              <marker id="fc-head" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0,0 L10,5 L0,10 z" fill="#94a3b8" />
              </marker>
            </defs>
            {arrows.map((a, i) => (
              <path key={i} d={a.d} pathLength="1" className={a.cross ? "cross" : ""} markerEnd="url(#fc-head)" style={{ animationDelay: `${(i + 1) * 90}ms` }} />
            ))}
          </svg>
          {steps.map((s, i) => (
            <button key={i} className={`fc-node ${s.kind}${s.error ? " err" : ""}${open === i ? " open" : ""}`}
                    style={{ gridRow: i + 1, gridColumn: LANE[s.kind], animationDelay: `${i * 90}ms` }}
                    onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}>
              <span className="fc-top"><span className="fc-ic">{ICON[s.kind]}</span><b>{s.title}</b></span>
              {s.facts[0] && <code>{s.facts[0]}</code>}
              {open === i && (
                <span className="fc-more">
                  <span className="fc-kind">{KIND[s.kind][0]}: {KIND[s.kind][1]}</span>
                  {s.text}
                  {s.facts.slice(1).map((x, j) => <code key={j}>{x}</code>)}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>
      <div className="flow-foot">
        Click a box for details. Before any change ships: unit tests for every scoring function and an eval suite of fixed questions run in CI.
        {m.flow?.ms ? ` This answer took ${(m.flow.ms / 1000).toFixed(1)} s.` : ""}
      </div>
    </div>
  );
}
