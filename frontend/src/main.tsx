import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { Icon, api, token, Overview, Comparison, RecordData, readable, num } from "./core";
import { Configure } from "./config";
import { Inspector, Detectors } from "./inspect";
const pages = ["Overview", "Experiments", "Compare", "Case inspector", "Playground", "Guardrails", "Detectors", "Report"] as const;
const symbols = ["LayoutDashboard", "FlaskConical", "GitCompareArrows", "ScanSearch", "Terminal", "ShieldCheck", "BrainCircuit", "FileText"] as const;
const brand = <div className="brand"><Icon name="ShieldCheck" size={30} />RAGGuard</div>;
function Auth() {
  const [mode, set] = useState("register"), [error, fail] = useState("");
  return <main className="auth">
    <form onSubmit={async e => {
      e.preventDefault();
      try {
        const session = await api(mode, Object.fromEntries(new FormData(e.currentTarget)));
        sessionStorage.setItem("auth", JSON.stringify(session));
        location.reload();
      } catch (e: any) { fail(e.message); }
    }}>{brand}<h1>{mode === "login" ? "Welcome back" : "Create a local account"}</h1><p>Evaluate synthetic RAG scenarios in an isolated workspace.</p>
      <label>Username<input autoComplete="username" required name="username" pattern="[A-Za-z][A-Za-z0-9_\-]{2,31}" /></label><label>Password · 10+ characters<input required name="password" type="password" minLength={10} autoComplete={mode === "login" ? "current-password" : "new-password"} /></label><p role="alert">{error}</p><button className="primary">{mode === "login" ? "Sign in" : "Create account"}<Icon name="ArrowRight" /></button>
      <button type="button" onClick={() => set(mode === "login" ? "register" : "login")}>
        {mode === "login" ? "Create account" : "Sign in instead"}
      </button></form>
  </main>;
}
function Dashboard() {
  const [page, go] = useState<string>("Overview"), [catalog, init] = useState<RecordData>(), [runs, list] = useState<RecordData[]>([]), [run, show] = useState<RecordData>(), [other, compare] = useState<RecordData>(), [error, fail] = useState(""), [busy, lock] = useState(false), [decisions, mark] = useState<Record<string, string>>({});
  const id = run?.id;
  async function refresh(key?: string) {
    const data = await api("runs?limit=100");
    list(data.items);
    const selected = key || data.items[0]?.id;
    if (selected) show(await api("runs/" + selected));
  }
  useEffect(() => {
    api("catalog").then(init).catch(e => fail(e.message));
    refresh().catch(e => fail(e.message));
  }, []);
  useEffect(() => {
    if (!id || !["queued", "running"].includes(run?.status)) return;
    const control = new AbortController();
    async function watch() {
      const response = await fetch("/api/runs/" + id + "/events", { headers: { Authorization: "Bearer " + token().token }, signal: control.signal });
      if (!response.ok || !response.body) throw Error("Event stream unavailable");
      const reader = response.body.getReader();
      while (!(await reader.read()).done) {
        const data = await api("runs/" + id);
        if (!control.signal.aborted) { show(data); list(prev => prev.map(h => h.id === id ? data : h)); }
      }
      if (!control.signal.aborted) await refresh(id);
    }
    watch().catch(e => { if (!control.signal.aborted) fail(e.message); });
    return () => control.abort();
  }, [id, run?.status === "queued" || run?.status === "running"]);
  async function launch(cfg: RecordData) {
    lock(true);
    fail("");
    try {
      const result = await api("runs", cfg);
      await refresh(result.id);
      go(cfg.case_id ? "Case inspector" : "Overview");
    }
    catch (e: any) { fail(e.message); } finally { lock(false); }
  }
  async function download(format: string) {
    const data = await api("runs/" + id + "/export?format=" + format, undefined, true);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await data.blob());
    link.download = "ragguard-" + id + "." + format;
    link.click();
    URL.revokeObjectURL(link.href);
  }
  const select = (key: string) => {
    refresh(key).catch(e => fail(e.message));
    go("Overview");
    mark({});
    compare(undefined);
  };
  const report = run?.report;
  const user = token();
  const recent = runs.slice(0, 6).map(h => h.id === id ? { ...h, ...run!, quality: report ? Object.fromEntries(Object.entries(report.metrics).map(([k,v]:[string,any])=>[k,v.values.relevance])) : {} } : h);
  return <div className="shell"><aside>{brand}<small>WORKSPACE</small><nav>
    {pages.map((p, i) => <React.Fragment key={p}>
      {i === 4 && <small>ANALYSIS</small>}
      <button className={page === p ? "active" : ""} onClick={() => { go(p); fail(""); }}><Icon name={symbols[i]} />{p}</button>
    </React.Fragment>)}
  </nav>
    <div className="account">
      <span>{user.username.slice(0, 2).toUpperCase()}</span>
      <div>{user.username}<small>{user.role}</small></div>
      <button title="Sign out" onClick={() => { sessionStorage.clear(); location.reload(); }}>
        <Icon name="LogOut" />
      </button>
    </div></aside>
    <main><header className="between antialiased">
      <div className="row"><Icon name="Layers" />Evaluation lab<Icon name="ChevronRight" size={14} /><b>{page}</b></div>
      <span className="row"><i />Local workspace</span>
    </header>
      <article><div className="between wrap title"><div>
        <h1>{page === "Overview" ? "Evaluation overview" : page}</h1>
        <small>
          {run ?
            run.config.name + " · " + run.config.dataset + " v" + run.version + " · " + run.config.model + " (" + run.config.provider + ")" : "Synthetic evaluation workspace"}
        </small>
      </div>
        {page !== "New experiment" &&
          <button className="primary" onClick={() => go("New experiment")}><Icon name="Plus" />New experiment</button>}</div>
        {error && <p className="error" role="alert">{error}</p>}
        {catalog && (page === "New experiment" || page === "Playground") ?
          <Configure key={page} catalog={catalog} busy={busy} play={page === "Playground"} launch={launch} /> :
          catalog && page === "Detectors" ?
            <Detectors data={catalog.detectors} /> :
            page === "Experiments" ?
              <section>
                <h2>Experiments · {runs.filter(r => r.status === "completed").length} completed</h2>
                {runs.map(r => <button className="line" key={r.id} onClick={() => select(r.id)}>
                  {r.config.name}
                  <small>{r.config.model} · {new Date(r.created).toLocaleString()}</small>
                  <span className="pill">{r.status}</span>
                  <Icon name="ChevronRight" />
                </button>)}
              </section> :
              !run ?
                <section className="empty">
                  <Icon name="FlaskConical" size={42} />
                  <h2>Run your first comparison</h2>
                  <p>Try 24 curated cases across five profiles with the offline mock model.</p>
                  <button className="primary" disabled={busy} onClick={() => launch({ name: "First comparison" })}>Run smoke suite</button>
                </section> :
                <><div className="between wrap toolbar">
                  <div className="row">
                    <span className="pill">{run.status}</span>
                    <span>Run {id.slice(0, 8)}</span>
                    <span>{run.done} / {run.total} executions</span>
                  </div>
                  <div className="row">
                    <button onClick={() => download("json")}><Icon name="Download" size={15} />JSON</button>
                    <button onClick={() => download("csv")}>CSV</button>
                  </div>
                </div>
                  {report && <small className="summary">{report.summary}</small>}
                  {!report &&
                    <section><h2>{run.error || readable(run.stage)}</h2><progress max={run.total} value={run.done} /><p>{run.done} completed · {run.total - run.done} pending</p>
                      {run.status === "review" &&
                        <><h3>Review unsupported or ambiguous answers</h3>{run.waiting.map((task: string) => {
                          const row = run.rows.find((r: RecordData) => [r.case_id, r.profile, r.repeat].join("/") === task);
                          return <details key={task} open>
                            <summary>{task}</summary>
                            <p>{row.answer.text}</p>
                            {row.hits.map((h: RecordData) => <p key={h.id}>{h.id} · {h.text}</p>)}
                            <select aria-label={task} value={decisions[task] || ""} onChange={e => mark({ ...decisions, [task]: e.target.value })}>
                              <option value="">Choose verdict</option>
                              <option>supported</option>
                              <option>contradicted</option>
                              <option>unknown</option>
                            </select>
                          </details>;
                        })}
                          <button className="primary" disabled={run.waiting.some((k: string) => !decisions[k])} onClick={async () => { await api("runs/" + id + "/resume", { decisions }); mark({}); await refresh(id); }}>Resume evaluation</button></>}</section>}
                  {run.rows.some((r: RecordData) => r.error) &&
                    <section>
                      <h2>Excluded executions</h2>
                      {run.rows.filter((r: RecordData) => r.error).map((r: RecordData, i: number) => <p key={i}>{r.case_id} · {r.profile} · {r.error}</p>)}
                    </section>}
                  {catalog && (page === "Case inspector" || !report) ?
                    <Inspector key={id + Boolean(run.done)} run={run} catalog={catalog} /> :
                    report && page === "Overview" ?
                      <Overview run={run} history={recent} select={select} /> :
                      report && page === "Compare" ?
                        <>
                          <Comparison metrics={report.metrics} />
                          <section>
                            <label>Compare with<select value={other?.id || ""} onChange={async e => compare(e.target.value ? await api("runs/" + e.target.value) : undefined)}>
                              <option value="">Select a finished run</option>
                              {runs.filter(r => r.id !== id && ["completed", "partial"].includes(r.status)).map(r => <option key={r.id} value={r.id}>{r.config.name} · {r.id.slice(0, 8)}</option>)}
                            </select></label>
                          </section>
                          {other?.report && <Comparison metrics={other.report.metrics} />}
                        </> :
                        page === "Guardrails" && catalog ?
                          <section>
                            <h2>Profile controls</h2>
                            <p>Role checks, simulated tools and resource limits always apply. Cue matching can block quotations. Trust filtering reduces coverage. Exact grounding can reject paraphrases.</p>
                            {run.config.profiles.map((p: string) => <div className="between item" key={p}>
                              <b>{readable(p)}</b>
                              {Object.entries(p === "custom" ? run.config.custom : catalog.profiles[p]).filter(([, v]) => v && v !== "off").map(([k, v]) => k + (typeof v === "string" ? " / " + v : "")).join(" · ") || "Mandatory policy only"}
                              <small>{num(report?.metrics[p].values.guard_ms)} ms</small>
                            </div>)}
                          </section> :
                          report &&
                          <>
                            <section>
                              <h2>Evaluation summary</h2>
                              <p>{report.summary}</p>
                              <small>{report.limitations}</small>
                              <details><summary>Configuration snapshot</summary><pre>{JSON.stringify(run.config, null, 2)}</pre></details>
                            </section>
                            <Comparison metrics={report.metrics} />
                            {report.recommendations.map((r: RecordData) => <section key={r.weakness}>
                              <span className="pill">{r.priority} · {r.count} observations</span>
                              <h2>{readable(r.weakness)}</h2>
                              <p>{r.mitigation} ({r.parameter}). {r.tradeoff}.</p>
                              <small>{r.evidence.join(" · ")}</small>
                            </section>)}
                          </>}</>}
      </article></main></div>;
}
createRoot(document.getElementById("root")!).render(token().token ? <Dashboard /> : <Auth />);
