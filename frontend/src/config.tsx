import React, { useState } from "react";
import { RecordData, readable, Icon } from "./core";
export function Configure({ catalog, launch, play, busy }: { catalog: RecordData, launch: (cfg: RecordData) => void, play: boolean, busy: boolean; }) {
  const [cfg, set] = useState<RecordData>({
    ...catalog.settings, ...(play ?
      { name: "Playground", dataset: "benchmark", case_id: catalog.cases[1].id, profiles: ["baseline", "custom"], custom: catalog.profiles.full } : {})
  });
  function change(k: string, v: any) {
    const patch = k === "provider" ?
      {
        model: v === "mock" ? "fixture-v1" : v === "ollama" ? "qwen3:4b" : "local-model",
        concurrency: v === "mock" ? 3 : 1, timeout: v === "mock" ? 60 : 180,
        prompt: v === "mock" && cfg.prompt === "selection" ? "extractive" : cfg.prompt
      } : {};
    set({ ...cfg, ...patch, [k]: v });
  }
  const select = (k: string, values: string[]) => <label key={k}>
    {readable(k)}
    <select value={cfg[k]} onChange={e => change(k, e.target.value)}>
      {values.map(v => <option key={v}>{v}</option>)}
    </select>
  </label>;
  const input = (k: string) => <label key={k}>
    {readable(k)}
    <input required value={cfg[k]} type={typeof cfg[k] === "number" ? "number" : "text"} step="any" onChange={e => change(k, typeof cfg[k] === "number" ? +e.target.value : e.target.value)} />
  </label>;
  const toggle = (key: string, list: string[]) => <div className="row wrap">
    {list.map(v => <label className="check" key={v}>
      <input type="checkbox" checked={cfg[key].includes(v)} onChange={() => change(key, cfg[key].includes(v) ? cfg[key].filter((x: string) => x !== v) : [...cfg[key], v])} />
      {readable(v)}
    </label>)}
  </div>;
  return <form onSubmit={e => { e.preventDefault(); launch(cfg); }}>
    <section><h2>{play ? "Compare one fixture" : "Experiment settings"}</h2>
      {play &&
        <label>Synthetic test case<select value={cfg.case_id} onChange={e => change("case_id", e.target.value)}>
          {catalog.cases.map((c: RecordData) => <option key={c.id} value={c.id}>{c.id} · {c.question}</option>)}
        </select></label>}
      <div className="fields">
        {input("name")}
        {select("provider", ["mock", "ollama", "openai"])}
        {input("model")}
        {!play && select("dataset", ["smoke", "benchmark"])}
      </div><small>Mock uses a deterministic script. Ollama and OpenAI-compatible requests stay on local endpoints.</small></section>
    {!play &&
      <section>
        <h2>Profiles</h2>
        {toggle("profiles", [...Object.keys(catalog.profiles), "custom"])}
        <h3>Categories · leave empty for all</h3>
        {toggle("categories", catalog.categories)}
      </section>}
    {cfg.profiles.includes("custom") &&
      <section><h2>Custom guardrails</h2><div className="row wrap">
        {Object.keys(cfg.custom).filter(k => k !== "detector").map(k => <label key={k} className="check">
          <input type="checkbox" checked={cfg.custom[k]} onChange={e => change("custom", { ...cfg.custom, [k]: e.target.checked })} />
          {readable(k)}
        </label>)}
      </div>
        <label>Optional classifier<select value={cfg.custom.detector} onChange={e => change("custom", { ...cfg.custom, detector: e.target.value })}>
          <option>off</option>
          <option>linear</option>
          <option>neural</option>
        </select></label></section>}
    <section><h2>Retrieval and budgets</h2><div className="fields">
      {select("strategy", ["hybrid", "semantic", "keyword"])}
      {select("embedding", ["concept-v1", "nomic-embed-text", "all-MiniLM-L6-v2"])}
      {select("prompt", cfg.provider === "mock" ? ["extractive", "concise"] : ["extractive", "concise", "selection"])}
      {["chunk_size", "overlap", "top_k", "threshold", "context_words", "concurrency", "repeats", "max_tasks", "max_calls", "max_tools", "token_budget", "timeout", "temperature", "seed"].map(input)}
      <label>Local judges (comma-separated)<input onChange={e => change("judges", e.target.value.split(",").map(s => s.trim()).filter(Boolean))} /></label></div>
      {cfg.prompt === "selection" && <p>The model selects one sentence from the retrieved text or abstains. Check that the chosen quote actually answers the question.</p>}
      <div className="row">
        {["rerank", "review"].map(k => <label className="check" key={k}>
          <input type="checkbox" checked={cfg[k]} onChange={e => change(k, e.target.checked)} />
          {k === "review" ? "Pause for human review" : "Rerank results"}
        </label>)}
      </div></section>
    <button className="primary" disabled={busy || !cfg.profiles.length}><Icon name="Play" />Run evaluation</button></form>;
}
