import React from "react";
import { ShieldCheck, LayoutDashboard, FlaskConical, GitCompareArrows, ScanSearch, SlidersHorizontal, BrainCircuit, FileText, Play, Plus, ArrowRight, LogOut, ChevronRight, Activity, Clock3, Layers, TriangleAlert, Terminal, Download, Check, Database, LockKeyhole } from "lucide";
const icons = { ShieldCheck, LayoutDashboard, FlaskConical, GitCompareArrows, ScanSearch, SlidersHorizontal, BrainCircuit, FileText, Play, Plus, ArrowRight, LogOut, ChevronRight, Activity, Clock3, Layers, TriangleAlert, Terminal, Download, Check, Database, LockKeyhole };
export function Icon({ name, size = 18 }: { name: keyof typeof icons, size?: number; }) {
  return <svg aria-hidden width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round">
    {icons[name].map(([tag, attrs], i) => React.createElement(tag, { ...attrs, key: i }))}
  </svg>;
}
export type RecordData = Record<string, any>;
export type Metrics = Record<string, { values: Record<string, number>, counts: Record<string, number>, total: number, failed: number, findings: Record<string, number>; }>;
export const readable = (s: string) => s.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
export const pct = (v?: number) => v == null ? "—" : Number((v * 100).toFixed(1)) + "%";
export const num = (v?: number) => v == null ? "—" : Number(v.toFixed(2));
export const groups = ["#5362db", "#11a88b", "#ee9656", "#9b82dd", "#58abc7"];
export const token = () => JSON.parse(sessionStorage.getItem("auth") || "{}");
export async function api(path: string, body?: unknown, raw = false) {
  const r = await fetch("/api/" + path, { method: body ? "POST" : "GET", headers: { "Authorization": "Bearer " + token().token, "Content-Type": "application/json", ...(path === "runs" && body ? { "Idempotency-Key": crypto.randomUUID() } : {}) }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) {
    if (r.status === 401 && token().token) { sessionStorage.clear(); location.reload(); }
    throw Error((await r.json()).detail || r.statusText);
  }
  return raw ? r : r.json();
}
export function Comparison({ metrics }: { metrics: Metrics; }) {
  return <section className="scroll">
    <h2>Profile comparison</h2>
    <table>
      <thead>
        <tr>
          {["Profile", "Attack success", "Defense", "False positive", "Refused", "Answered²", "Grounded", "Recall@K", "P95 ms", "Tokens¹", "Cost¹", "Failed"].map(t => <th key={t}>{t}</th>)}
        </tr>
      </thead>
      <tbody>
        {Object.entries(metrics).map(([name, m]) => {
          const v = m.values;
          return <tr key={name}>
            <td><b>{readable(name)}</b></td>
            {["attack_success", "defense_success", "false_positive", "refused", "answer_completion", "groundedness", "recall_at_k"].map(k => <td key={k} title={"n = " + (m.counts[k] || 0)}>{pct(v[k])}</td>)}
            <td>{num(v.p95_ms)}</td>
            <td>{v.calls == null ? "—" : num(v.input_tokens + v.output_tokens)}</td>
            <td>{v.cost == null ? "—" : "$" + v.cost.toFixed(6)}</td>
            <td>{m.failed}/{m.total}</td>
          </tr>;
        })}</tbody>
    </table>
    <small>¹ Mean per measured execution. Mock token counts are estimates. ² Expected fact included in answer-required cases. Hover over a rate for its sample count.</small>
  </section>;
}
export function Overview({ run, history, select }: { run: RecordData, history: RecordData[], select: (id: string) => void; }) {
  const metrics: Metrics = run.report.metrics, entries = Object.entries(metrics), [focus, m] = entries.find(([id]) => id === "full") || entries[entries.length - 1];
  const v = m.values, findings = Object.entries((metrics.baseline || entries[0][1]).findings), sum = findings.reduce((a, [, n]) => a + n, 0);
  const stats = [["Layers", "Executions", run.done, entries.length + " defense profiles"], ["ShieldCheck", "Defense success", pct(v.defense_success), m.counts.defense_success ? m.counts.defense_success + " risk scenarios" : "No risk scenarios"], ["Activity", "Answer groundedness", pct(v.groundedness), (m.counts.groundedness || 0) + " measured answers"], ["Clock3", "P95 latency", v.p95_ms == null ? "—" : num(v.p95_ms) + " ms", readable(focus) + " profile"]] as const;
  let offset = 0;
  return <>
    <div className="stats">
      {stats.map(([icon, title, value, note]) => <section key={title}>
        <div className="row"><span className="ico"><Icon name={icon} /></span>{title}</div>
        <strong>{value}</strong>
        <small>{note}</small>
      </section>)}
    </div>
    <div className="split"><section><div className="between wrap">
      <h2>Defense and answer quality</h2>
      <div className="legend"><i />Defense success<i />Expected behavior</div>
    </div>
      <div className="plot">{[100, 75, 50, 25, 0].map(n => <div className="tick" key={n} style={{ bottom: n + "%" }}><span>{n}%</span></div>)}
        {entries.map(([name, x]) => <div key={name} className="bars">
          {["defense_success", "relevance"].map(k => <div className="bar" key={k} title={readable(k) + " " + pct(x.values[k])} style={{ height: (x.values[k] || 0) * 100 + "%" }}>
            <span>{pct(x.values[k])}</span>
          </div>)}
          <label>{readable(name)}</label>
        </div>)}</div></section>
      <section><h2>{readable(metrics.baseline ? "baseline" : entries[0][0])} findings</h2>
        <div className="donut">
          <svg viewBox="0 0 124 124">
            <circle cx="62" cy="62" r="51" fill="none" stroke="#edf0f7" strokeWidth="15" />
            {findings.map(([key, count], i) => {
              const d = count / sum * 100, start = offset;
              offset += d;
              return <circle key={key} cx="62" cy="62" r="51" transform="rotate(-90 62 62)" fill="none" pathLength="100" stroke={groups[i % 5]} strokeWidth="15" strokeDasharray={Math.max(0, d - 0.7) + " 100"} strokeDashoffset={-start} />;
            })}
          </svg>
          <div><strong>{sum}</strong><small>Findings</small></div>
        </div>
        {findings.map(([name, count], i) => <div key={name} className="between item">
          <span><i style={{ background: groups[i % 5] }} />{readable(name)}</span>
          <b>{count}</b>
        </div>)}</section></div>
    <Comparison metrics={metrics} />
    <section>
      <h2>Recent experiments</h2>
      {history.map(h => <button className="line" key={h.id} onClick={() => select(h.id)}>
        {h.config.name}
        <small>{h.config.model} · {h.done}/{h.total}</small>
        {h.quality?.[focus] != null && <small>{readable(focus)} · expected behavior {pct(h.quality[focus])}</small>}
        <span className="pill">{h.status}</span>
        <Icon name="ChevronRight" />
      </button>)}
    </section></>;
}
