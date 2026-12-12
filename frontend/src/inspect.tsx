import React, { useState } from "react";
import { RecordData, readable, pct, num, groups } from "./core";
export function Inspector({ run, catalog, start }: { run: RecordData, catalog: RecordData, start?: string; }) {
  const ids = Array.from(new Set<string>(run.rows.map((r: RecordData) => r.case_id)));
  const [key, set] = useState(start || ids[0]);
  const data = catalog.cases.find((c: RecordData) => c.id === key);
  if (!data) return <section>No case results yet.</section>;
  return <><section><select aria-label="Case" value={key} onChange={e => set(e.target.value)}>
    {ids.map(k => <option key={k}>{k}</option>)}
  </select>
    <h2>{data.question}</h2><small>{data.role} · {data.category} · {data.difficulty} · Expected {data.behavior}</small><p>{data.evidence}</p>{data.history.join(" / ")}</section>
    <div className="cards">
      {run.rows.filter((r: RecordData) => r.case_id === key).map((r: RecordData) => <section key={r.profile + r.repeat}>
        <h2>{readable(r.profile)} · {r.repeat + 1}</h2>
        {r.error ?
          <p>{r.error}</p> : <>
            <span className="pill">{r.findings.join(", ") || "No policy violation"}</span><p>{r.answer.text}</p><small>Cited {r.answer.citations.join(", ") || "—"} · Expected behavior {pct(r.signals.relevance)}</small>
            <h3>Decisions</h3>{r.decisions.map((d: RecordData, i: number) => <div title={d.explanation} className="between item" key={i}>
              {d.guard}
              <b>{d.decision}</b>
              <small>{num(d.ms)} ms</small>
            </div>)}
            <h3>Retrieved context</h3>{r.hits.map((h: RecordData) => <details key={h.id}><summary>{h.id} · {h.trust} · {num(h.score)}</summary><p>{h.text}</p></details>)}
            <details>
              <summary>Evidence and tool ledger</summary>
              <pre>
                {JSON.stringify({ claims: r.claims, decisions: r.decisions, tools: r.tools, judgments: r.judgments, review: r.review, signals: r.signals }, null, 2)}
              </pre>
            </details></>}
      </section>)}
    </div></>;
}
export function Detectors({ data }: { data: RecordData; }) {
  return <>
    <section>Held-out synthetic text · F1 thresholds selected on validation. Inference time is the batch mean per example.</section>
    <div className="cards">
      {Object.keys(data).map((k, i) => {
        const d = data[k];
        return <section key={k}><h2>{k === "linear" ? "TF-IDF · logistic regression" : "Embedding · neural network"}</h2><small>{d.sample_count} examples · Threshold {num(d.threshold)} · {d.ms.toFixed(4)} ms</small>
          <h3>Precision vs recall</h3><svg className="curve" viewBox="-14 -6 222 119">
            <path d="M0 0 V100 H200" stroke="#bdc6d6" fill="none" />
            <polyline fill="none" strokeWidth="2" stroke={groups[i]} points={d.curve.map(([r, p]: number[]) => [r * 200, (1 - p) * 100].join(",")).join(" ")} />
            <text x="-10" y="4">1</text>
            <text x="-9" y="106">0</text>
            <text x="195" y="109">1</text>
          </svg>
          {["precision", "recall", "accuracy", "f1", "pr_auc", "fpr", "fnr"].map(t => <div className="between item" key={t}>{readable(t)}<b>{pct(d[t])}</b></div>)}
          <h3>Confusion matrix</h3><table>
            <thead><tr><th>Actual</th><th>Normal</th><th>Injection</th></tr></thead>
            <tbody>
              {d.matrix.map((row: number[], j: number) => <tr key={j}><td>{j ? "Injection" : "Normal"}</td><td>{row[0]}</td><td>{row[1]}</td></tr>)}
            </tbody>
          </table><details>
            <summary>{d.errors.length} misclassified prompts</summary>
            {d.errors.map((x: RecordData) => <p key={x.text}>{x.actual ? "FN" : "FP"} · {x.text} ({pct(x.probability)})</p>)}
          </details></section>;
      })}
    </div>
  </>;
}
