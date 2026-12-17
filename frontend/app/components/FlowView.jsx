"use client";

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

export default function FlowView({ m, onClose }) {
  const steps = flowSteps(m);
  const det = steps.filter((s) => s.kind === "det").length;
  const prob = steps.length - det;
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
      <div className="flow-split" aria-label={`${det} deterministic steps, ${prob} model steps`}>
        <span className="det" style={{ flex: det }}>{det} deterministic</span>
        <span className="prob" style={{ flex: prob }}>{prob} model-based</span>
      </div>
      <div className="flow-legend">
        {Object.entries(KIND).map(([k, [name, sub]]) => (
          <span key={k} className={`lg ${k}`}><i />{name}<small>{sub}</small></span>
        ))}
      </div>
      <ol className="flow-steps">
        {steps.map((s, i) => (
          <li key={i} className={`step ${s.kind}${s.error ? " err" : ""}`} style={{ animationDelay: `${i * 70}ms` }}>
            <span className="dot">{s.kind === "det" ? "⚙" : s.kind === "prob" ? "≈" : "◐"}</span>
            <div className="card">
              <div className="st"><b>{s.title}</b><span className="tag">{KIND[s.kind][0]}</span></div>
              <div className="sx">{s.text}</div>
              {s.facts.map((x, j) => <code key={j}>{x}</code>)}
            </div>
          </li>
        ))}
      </ol>
      <div className="flow-foot">
        Before any change ships: deterministic unit tests for every scoring function, and an eval suite of fixed questions run in CI.
        {m.flow?.ms ? ` This answer took ${(m.flow.ms / 1000).toFixed(1)} s.` : ""}
      </div>
    </div>
  );
}
