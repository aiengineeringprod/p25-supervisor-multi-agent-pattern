import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, BookOpen, Braces, ChevronRight, CircleHelp, Code2, ExternalLink, Gauge, Layers, ListTree,
  LogOut, Network, Play, ShieldCheck, Square, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import SupervisorGraph from "./SupervisorGraph";
import { EventTrail, WorkerOutputs } from "./RouteLog";
import {
  budgetMeters, describeOutcome, formatMs, formatReason, formatStatus, inRange, shortId, validatePurpose, validateTask,
} from "./logic";
import { isActive } from "./types";
import type {
  ApiOperation, OpsSummary, Reason, Run, RunEvent, ScenarioInfo, Session, WorkerInfo,
} from "./types";

const KNOWLEDGE_PAGES: { label: string; icon: LucideIcon }[] = [
  { label: "About this Project", icon: BookOpen },
  { label: "From the Book", icon: BookOpen },
  { label: "Code Explained", icon: Code2 },
  { label: "Tools & Frameworks", icon: Layers },
  { label: "Term Glossary", icon: BookOpen },
  { label: "API Explorer", icon: Braces },
];
const WRITER_ROLES = ["operator", "steward"];
const DEFAULT_LIMITS = { step: 6, handoffs: 5, tokens: 6000, deadline: 10, retries: 2 };

const message = (failure: unknown, fallback: string) => (failure instanceof Error ? failure.message : fallback);

function Badge({ status, reason }: { status: string; reason?: Reason | null }) {
  const tone = reason === "completed" ? "completed" : status === "failed" ? "failed" : status;
  return <span className={`status status-${tone}`}><span />{reason ? formatReason(reason) : formatStatus(status)}</span>;
}

function RunDetail({ run, events, audit, writer, onCancel }: {
  run: Run; events: RunEvent[]; audit: RunEvent[]; writer: boolean; onCancel: (id: string) => void;
}) {
  const active = isActive(run);
  const animate = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  return <>
    <div className="card-heading"><div><span className="eyebrow">RUN {shortId(run.id)} / {run.scenario}</span>
      <h2>{run.task_preview}</h2></div><Badge status={run.status} reason={run.termination_reason} /></div>
    <p className="outcome-line" role="status">{describeOutcome(run)}</p>
    <h3 className="sub-heading">Supervisor graph</h3>
    <SupervisorGraph run={run} events={events} animate={animate && active} />
    <h3 className="sub-heading">Route path</h3>
    <div className="route-path" data-testid="route-path">
      {run.route_path.length === 0 ? <span className="muted">No worker ran.</span>
        : run.route_path.map((worker, index) => <span className="route-chip" key={`${worker}-${index}`}>
          <Network size={12} /> {index + 1}. {worker}</span>)}
    </div>
    <h3 className="sub-heading">Budgets</h3>
    <div className="meter-grid">{budgetMeters(run, active).map((meter) => <div className={`meter meter-${meter.tone}`} key={meter.key} data-meter={meter.key}>
      <span>{meter.label}</span><strong>{meter.used} of {meter.limit}</strong>
      <div className="meter-track" aria-hidden="true"><div style={{ width: `${Math.round(meter.ratio * 100)}%` }} /></div>
      <small>{meter.unit}</small></div>)}</div>
    <div className="receipt-footer"><span>Trace {run.trace_id.slice(0, 16)} / correlation {run.correlation_id.slice(0, 12)}</span>
      {active && writer && <button className="danger small" onClick={() => onCancel(run.id)}><Square size={12} /> Cancel</button>}</div>
    {run.answer && <div className="answer-box"><span className="eyebrow">ANSWER / WRITTEN FROM WORKER EVIDENCE</span><p>{run.answer}</p>
      {run.citations.length > 0 && <small>Cites {run.citations.join(", ")}</small>}</div>}
    <h3 className="sub-heading">Worker outputs (untrusted data)</h3>
    <WorkerOutputs run={run} />
    <div className="knowledge-grid detail-grid">
      <article className="card"><h3><ListTree size={14} /> Event trail</h3><EventTrail events={events} /></article>
      <article className="card"><h3><ShieldCheck size={14} /> Audit</h3>
        {audit.length === 0 ? <p className="muted">No gate decisions yet.</p> :
          <ul className="evidence-list">{audit.filter((event) => event.kind === "policy" || event.kind === "guard").map((event) =>
            <li key={event.seq}><span className={`audit-dot audit-${event.outcome === "denied" ? "denied" : "allowed"}`} />
              <div><strong>{event.subject}</strong><small>{event.actor} / {event.outcome} / {event.summary}</small></div></li>)}</ul>}
        <p className="muted">Usage: {run.usage.steps} steps, {run.usage.handoffs} handoffs, {run.usage.retries} retries, {run.usage.injection_flags} injection flags, ${run.estimated_cost_usd.toFixed(5)} estimated.</p>
      </article>
    </div>
    {!writer && <p className="muted">Your role can read runs but not start or cancel them.</p>}
  </>;
}

export default function App() {
  const [page, setPage] = useState("Run Lab");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([]);
  const [workers, setWorkers] = useState<WorkerInfo[]>([]);
  const [ops, setOps] = useState<OpsSummary | null>(null);
  const [purpose, setPurpose] = useState("Answer a leave-policy question");
  const [task, setTask] = useState("How is annual leave accrued?");
  const [scenario, setScenario] = useState("research-and-write");
  const [limits, setLimits] = useState(DEFAULT_LIMITS);
  const [module, setModule] = useState("graph");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", "X-API-Key": key, ...init?.headers },
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(`${data?.error?.code || response.status}: ${data?.error?.message || "Request failed"}`);
    return data as T;
  }, [key]);

  const refreshRuns = useCallback(async () => {
    try { setRuns(await api<Run[]>("/api/v1/runs?limit=30")); } catch (failure) { setError(message(failure, "Run refresh failed")); }
  }, [api]);

  // Run list: fast polling while anything is active, slow otherwise.
  useEffect(() => {
    if (!session) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      let active = false;
      try {
        const result = await api<Run[]>("/api/v1/runs?limit=30");
        if (!disposed) { setRuns(result); active = result.some(isActive); }
      } catch (failure) { if (!disposed) setError(message(failure, "Run refresh failed")); }
      if (!disposed) timer = setTimeout(() => { void tick(); }, active ? 600 : 3000);
    };
    void tick();
    return () => { disposed = true; clearTimeout(timer); };
  }, [api, session]);

  // Selected run: the ordered event trail follows the run until it finishes.
  const selectedRun = runs.find((run) => run.id === selectedId) ?? runs[0];
  const selectedActive = selectedRun ? isActive(selectedRun) : false;
  useEffect(() => {
    if (!session || !selectedRun) { setEvents([]); return; }
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const trail = await api<RunEvent[]>(`/api/v1/runs/${selectedRun.id}/events`);
        if (!disposed) setEvents(trail);
      } catch (failure) { if (!disposed) setError(message(failure, "Trail refresh failed")); }
      if (!disposed && selectedActive) timer = setTimeout(() => { void load(); }, 500);
    };
    void load();
    return () => { disposed = true; clearTimeout(timer); };
  }, [api, session, selectedRun?.id, selectedActive]);

  useEffect(() => {
    if (!session) return;
    api<ScenarioInfo[]>("/api/v1/scenarios").then(setScenarios).catch((failure: unknown) => setError(message(failure, "Scenarios unavailable")));
    api<WorkerInfo[]>("/api/v1/workers").then(setWorkers).catch((failure: unknown) => setError(message(failure, "Workers unavailable")));
  }, [api, session]);

  useEffect(() => {
    if (page !== "Operations" || !session) return;
    let disposed = false;
    const load = () => api<OpsSummary>("/api/v1/ops/summary").then((summary) => { if (!disposed) setOps(summary); })
      .catch((failure: unknown) => { if (!disposed) setError(message(failure, "Summary unavailable")); });
    void load();
    const timer = setInterval(() => { void load(); }, 4000);
    return () => { disposed = true; clearInterval(timer); };
  }, [api, page, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => { if (!disposed) setSource(result.source); })
      .catch((failure: unknown) => { if (!disposed) setError(message(failure, "Source loading failed")); });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    api<{ paths: Record<string, Record<string, { summary?: string }>> }>("/openapi.json").then((schema) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post", "delete"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "OpenAPI loading failed")); });
    return () => { disposed = true; };
  }, [api, page]);

  const connect = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Connection failed");
      setKey(keyDraft); setKeyDraft(""); setSession(result);
    } catch (failure) { setError(message(failure, "Connection failed")); }
    finally { setBusy(false); }
  };

  const chooseScenario = (name: string) => {
    setScenario(name);
    const sample = scenarios.find((item) => item.name === name)?.sample_task;
    if (sample) setTask(sample);
  };

  const start = async (event: FormEvent) => {
    event.preventDefault();
    if (!session) return;
    const problem = validateTask(task) ?? validatePurpose(purpose);
    const limitProblem = !inRange(limits.step, 1, 12) ? "Steps must be 1 to 12."
      : !inRange(limits.handoffs, 1, 8) ? "Handoffs must be 1 to 8."
      : !inRange(limits.tokens, 500, 20000) ? "Tokens must be 500 to 20000."
      : !inRange(limits.deadline, 1, 30) ? "Deadline must be 1 to 30 seconds."
      : !inRange(limits.retries, 0, 3) ? "Retries must be 0 to 3." : null;
    if (problem || limitProblem) { setError(problem || limitProblem || ""); return; }
    setBusy(true); setError("");
    try {
      const run = await api<Run>("/api/v1/runs", {
        method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          tenant_id: session.tenant_id, caller_id: session.caller_id, purpose, task, scenario,
          step_budget: limits.step, handoff_budget: limits.handoffs, token_budget: limits.tokens,
          deadline_seconds: limits.deadline, max_retries: limits.retries,
        }),
      });
      setSelectedId(run.id);
      setRuns((previous) => [run, ...previous.filter((item) => item.id !== run.id)]);
    } catch (failure) { setError(message(failure, "Run could not start")); }
    finally { setBusy(false); }
  };

  const cancel = async (id: string) => {
    try {
      await api(`/api/v1/runs/${id}/cancel`, { method: "POST" });
      await refreshRuns();
    } catch (failure) { setError(message(failure, "Cancellation failed")); }
  };

  const writer = session ? WRITER_ROLES.includes(session.role) : false;
  const activeCount = runs.filter(isActive).length;
  const lastFinished = runs.find((run) => !isActive(run));
  const nav = (label: string, Icon: LucideIcon, sub = false) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
    aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
    <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Network size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">25</span><div>Supervisor Multi-Agent<small>Volume 05 / Project 25</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {nav("Run Lab", Play)}{nav("Runs", ListTree)}{nav("Operations", Activity)}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {KNOWLEDGE_PAGES.map(({ label, icon }) => nav(label, icon, true))}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={() => {
            setKey(""); setSession(null); setRuns([]); setSelectedId(""); setEvents([]); setOps(null);
          }}><LogOut size={15} /></button>}</div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P25</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Tenant-scoped, deny by default</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use the key from your local .env (P25_OPERATOR_KEY or P25_READER_KEY). The key stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}

        {page === "Run Lab" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">PROJECT 25 / SUPERVISOR</span><h1>Route a task through specialists. Watch every gate.</h1>
            <p>The supervisor proposes each handoff. The gate decides. The graph lights up as each decision is made, and every worker output stays labelled as untrusted data.</p></div>
            <span className="chapter-tag"><Gauge size={14} /> {session?.provider === "azure" ? "Azure OpenAI" : "Fixture router"}</span></div>
          <div className="stat-grid">
            {[["RUNS", String(runs.length).padStart(2, "0"), "Visible to your tenant", ListTree],
              ["ACTIVE", String(activeCount), activeCount ? "Graph is live" : "Nothing running", Activity],
              ["LAST REASON", lastFinished ? formatReason(lastFinished.termination_reason) : "-", lastFinished ? lastFinished.scenario : "No finished run", ShieldCheck],
              ["POLICY", session?.policy_version ?? "-", session ? `Role ${session.role}` : "Connect first", Braces]].map(([label, value, caption, Icon]) => {
              const MetricIcon = Icon as LucideIcon;
              return <article className="stat-card" key={String(label)}><span>{String(label)}<MetricIcon size={16} /></span><strong>{String(value)}</strong><small>{String(caption)}</small></article>;
            })}
          </div>
          <div className="lab-grid">
            <article className="card configuration">
              <div className="card-heading"><div><span className="eyebrow">01 / START</span><h2>Start a supervised run</h2></div><Play size={20} className="teal" /></div>
              {!writer && session && <div className="notice">Your role ({session.role}) can read runs but not start them. Use an operator key.</div>}
              <form onSubmit={(event) => { void start(event); }} className="ingest-form">
                <label>Task<textarea aria-label="Task" rows={3} maxLength={500} value={task} onChange={(event) => setTask(event.target.value)} /></label>
                <div className="form-grid">
                  <label>Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
                  <label>Scenario<select aria-label="Scenario" value={scenario} onChange={(event) => chooseScenario(event.target.value)}>
                    {scenarios.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
                  </select></label>
                </div>
                <p className="muted scenario-desc">{scenarios.find((item) => item.name === scenario)?.description ?? "Scenarios load after you connect."}</p>
                <div className="limit-grid">
                  {([["step", "Steps", 1, 12], ["handoffs", "Handoffs", 1, 8], ["tokens", "Tokens", 500, 20000],
                    ["deadline", "Deadline (s)", 1, 30], ["retries", "Retries", 0, 3]] as const).map(([field, label, min, max]) =>
                    <label key={field}>{label}<input aria-label={label} type="number" min={min} max={max} value={limits[field]}
                      onChange={(event) => setLimits({ ...limits, [field]: Number(event.target.value) })} /></label>)}
                </div>
                <button className="primary" disabled={!session || busy || !writer}><Play size={14} /> {busy ? "Starting..." : "Start run"}</button>
              </form>
              <div className="boundary-note"><ShieldCheck size={15} /><p>The UI sends an Idempotency-Key with every start. Routing to the dispatcher without one is denied by the gate.</p></div>
            </article>
            <article className="card evidence-panel">
              {selectedRun ? <RunDetail run={selectedRun} events={events} audit={events} writer={writer} onCancel={(id) => { void cancel(id); }} />
                : <div className="empty"><Activity /><h3>No run selected</h3><p>Start a run, or pick one from the history below.</p></div>}
            </article>
          </div>
          <div className="section-subheading"><div><span className="eyebrow">RECENT RUNS</span><h2>Run history</h2></div></div>
          <RunsTable runs={runs} selectedId={selectedRun?.id ?? ""} onSelect={setSelectedId} />
        </section>}

        {page === "Runs" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">TENANT-SCOPED / ROUTES / GATES</span><h1>Runs</h1>
            <p>Every run in this tenant with its route path and termination reason. Other tenants' runs are not listed or addressable.</p></div>
          <div className="history-layout">
            <div className="card history-table"><RunsTable runs={runs} selectedId={selectedRun?.id ?? ""} onSelect={setSelectedId} /></div>
            <article className="card evidence-panel">
              {selectedRun ? <RunDetail run={selectedRun} events={events} audit={events} writer={writer} onCancel={(id) => { void cancel(id); }} />
                : <div className="empty"><ListTree /><h3>Select a run</h3><p>Its graph, route path, budgets and event trail appear here.</p></div>}
            </article>
          </div>
        </section>}

        {page === "Operations" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">OPERATIONS / 24 HOURS / TENANT</span><h1>Operations</h1>
            <p>Latency percentiles, outcomes, handoffs, loop detections, policy denials and estimated cost. Refreshes every four seconds.</p></div></div>
          {!ops ? <div className="empty card"><Activity /><h3>Loading</h3></div> : <>
            <div className="stat-grid">
              {[["P50 LATENCY", formatMs(ops.latency_ms.p50), "Finished runs"], ["P95 LATENCY", formatMs(ops.latency_ms.p95), "Finished runs"],
                ["P99 LATENCY", formatMs(ops.latency_ms.p99), "Finished runs"], ["RUNS (24H)", String(ops.runs_total), `${ops.runs_running} active`]].map(([label, value, caption]) =>
                <article className="stat-card" key={label}><span>{label}</span><strong>{value}</strong><small>{caption}</small></article>)}
            </div>
            <div className="stat-grid">
              {[["HANDOFFS", String(ops.handoffs), `${ops.worker_retries} retries`], ["POLICY DENIALS", String(ops.policy_denials), "Recorded in the trail"],
                ["LOOP DETECTIONS", String(ops.loop_detections), "Stopped at the guard"], ["TOKENS / COST", String(ops.tokens_total), `$${ops.estimated_cost_usd.toFixed(5)} estimated`]].map(([label, value, caption]) =>
                <article className="stat-card" key={label}><span>{label}</span><strong>{value}</strong><small>{caption}</small></article>)}
            </div>
            <div className="card reasons-card"><h2>Termination reasons</h2>
              {Object.keys(ops.by_reason).length === 0 ? <p className="muted">No finished runs in this window.</p> :
                Object.entries(ops.by_reason).map(([reason, count]) => <div className="reason-row" key={reason}>
                  <span>{formatReason(reason)}</span><div className="reason-bar"><span style={{ width: `${Math.round((count / Math.max(1, ops.runs_total)) * 100)}%` }} /></div><strong>{count}</strong>
                </div>)}
            </div>
          </>}
          <div className="knowledge-grid ops-grid">
            <article className="card"><h2>Workers and least-privilege roles</h2><table className="mini-table"><tbody>
              {workers.map((worker) => <tr key={worker.name}><td><code>{worker.name}</code></td><td>{worker.required_role}</td>
                <td>{worker.side_effect ? <span className="tag">side effect / key required</span> : <span className="tag">read only</span>}</td></tr>)}
            </tbody></table></article>
            <article className="card"><h2>Scenario catalogue</h2><table className="mini-table"><tbody>
              {scenarios.map((item) => <tr key={item.name}><td><code>{item.name}</code></td><td>{formatReason(item.expected_reason)}</td>
                <td><button className="text-button" onClick={() => { chooseScenario(item.name); setPage("Run Lab"); }}>Use</button></td></tr>)}
            </tbody></table></article>
          </div>
        </section>}

        {page === "API Explorer" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every operation below is loaded from the running backend's OpenAPI schema.</p></div>
            <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
          <div className="notice">Send X-API-Key on protected routes. Swagger authorization is separate and is not persisted.</div>
          <div className="api-list">{operations.map((operation) => <article className="card api-row" key={`${operation.method}${operation.path}`}>
            <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span><div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
          </article>)}</div>
          <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger</button>
          {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
          <div className="knowledge-grid api-examples"><article className="card"><h2>Start a supervised run</h2><pre>{JSON.stringify({
            tenant_id: session?.tenant_id || "learning-lab", caller_id: session?.caller_id || "local-operator",
            purpose: "Answer a leave-policy question", task: "How is annual leave accrued?", scenario: "research-and-write",
            step_budget: 6, handoff_budget: 5, token_budget: 6000, deadline_seconds: 10, max_retries: 2,
          }, null, 2)}</pre><p className="muted">Send an Idempotency-Key header. Repeat it with the same body to get the same run.</p></article>
          <article className="card"><h2>Termination reasons and codes</h2>
            <p><b>completed</b> (no error code)</p><p><b>budget_exhausted</b> STEP_BUDGET_EXHAUSTED, HANDOFF_BUDGET_EXHAUSTED, TOKEN_BUDGET_EXHAUSTED</p>
            <p><b>loop_detected</b> LOOP_DETECTED</p><p><b>timed_out</b> DEADLINE_EXCEEDED</p><p><b>cancelled</b> RUN_CANCELLED</p>
            <p><b>policy_denied</b> ROUTE_DENIED, ROLE_REQUIRED, IDEMPOTENCY_KEY_REQUIRED, EVIDENCE_REQUIRED, FINISH_WITHOUT_ANSWER</p>
            <p><b>dependency_failed</b> DEPENDENCY_TIMEOUT / DEPENDENCY_UNAVAILABLE</p><p><b>unknown_outcome</b> UNKNOWN_REMOTE_OUTCOME</p>
            <p><b>validation_failed</b> PROPOSAL_INVALID</p><p><b>HTTP</b> 401 AUTHENTICATION_REQUIRED, 403 IDENTITY_MISMATCH / ROLE_REQUIRED, 404 RUN_NOT_FOUND, 409 IDEMPOTENCY_CONFLICT / RUN_TERMINAL, 422 VALIDATION_FAILED, 429 CAPACITY_EXHAUSTED</p></article></div>
        </section>}

        {KNOWLEDGE_PAGES.some(({ label }) => label === page) && page !== "API Explorer" && <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        <footer><span>P25 / Supervisor Multi-Agent Pattern</span><span>Learning project. Deterministic router by default. No production certification.</span></footer>
      </main>
    </div>
  </div>;
}

function RunsTable({ runs, selectedId, onSelect }: { runs: Run[]; selectedId: string; onSelect: (id: string) => void }) {
  if (runs.length === 0) return <div className="empty"><Activity /><h3>No runs yet</h3><p>Start one in Run Lab to see its graph.</p></div>;
  return <table><thead><tr><th>Run</th><th>Status</th><th>Route</th><th>Handoffs</th><th>Started</th></tr></thead><tbody>
    {runs.map((run) => <tr key={run.id} className={run.id === selectedId ? "selected-row" : ""}>
      <td><button className="text-button" onClick={() => onSelect(run.id)}>{run.task_preview}</button><small>{shortId(run.id)} / {run.scenario}</small></td>
      <td><Badge status={run.status} reason={run.termination_reason} />{run.error_code && <small>{run.error_code}</small>}</td>
      <td>{run.route_path.length ? run.route_path.join(" > ") : "-"}</td>
      <td>{run.usage.handoffs} / {run.limits.handoff_budget}</td>
      <td>{new Date(run.created_at).toLocaleTimeString()}</td>
    </tr>)}</tbody></table>;
}
