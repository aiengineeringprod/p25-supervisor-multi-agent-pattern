import { ArrowRight, BookOpen, CheckCircle2, Code2, Gauge, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const CODE_TABS: [string, string][] = [
  ["graph", "LangGraph wiring: nodes and the conditional edges between them"],
  ["nodes", "Supervisor, gate, worker and finish nodes: budgets, retries and events"],
  ["gates", "Pure gate functions: registration, role, key, evidence, loop guard"],
  ["routing", "The deterministic routing policy the fixture router applies"],
  ["runner", "Run execution, hard deadline guard and final persistence"],
  ["researcher", "Worker one: read-only retrieval with sanitised output"],
  ["analyst", "Worker two: exact arithmetic parsed with ast, never eval"],
  ["writer", "Worker three: composes an answer only from evidence"],
  ["dispatcher", "Worker four: the side effect, deduplicated by idempotency key"],
  ["untrusted", "Instruction-like sentences are removed and counted"],
  ["budget", "Pure budget arithmetic"],
  ["store", "Tenant-scoped persistence of runs, events and side effects"],
  ["api", "HTTP routes, roles, identity checks and the error envelope"],
];

const LOOP_NODES = [
  { id: "sup", label: "Supervisor", x: 90, y: 110 },
  { id: "gate", label: "Gate", x: 300, y: 110 },
  { id: "work", label: "Worker", x: 510, y: 110 },
];

/** Inline SVG loop. The moving dot is an SVG animation that is not rendered when reduced motion is requested. */
export function HandoffLoop({ animate }: { animate: boolean }) {
  const path = "M90 110 L300 110 L510 110 C 510 30, 90 30, 90 110";
  return <figure className="infographic" aria-label="Supervisor handoff loop">
    <svg viewBox="0 0 600 170" role="img">
      <path d={path} className="loop-rail" fill="none" />
      {LOOP_NODES.map((node) => <g key={node.id} transform={`translate(${node.x} ${node.y})`}>
        <circle r="34" className="loop-node" />
        <text y="5" textAnchor="middle" className="loop-label">{node.label}</text>
      </g>)}
      <text x="300" y="30" textAnchor="middle" className="loop-caption">each lap spends one handoff; the loop guard stops a third identical lap</text>
      {animate && <circle r="6" className="loop-dot">
        <animateMotion dur="5.5s" repeatCount="indefinite" path={path} />
      </circle>}
    </svg>
    <figcaption className="infographic-caption">Propose, gate, act, return. Every lap is bounded.</figcaption>
  </figure>;
}

const BUDGET_ROWS = [
  ["Steps", "supervisor decisions", 0.6], ["Handoffs", "worker dispatches", 0.4], ["Tokens", "reserve checked first", 0.3],
  ["Retries", "per handoff", 0.5], ["Deadline", "wall clock, hard guard", 0.7],
];

export function BudgetRails({ animate }: { animate: boolean }) {
  return <figure className="infographic budget-rails">
    {BUDGET_ROWS.map(([label, caption, ratio]) => <div className="rail-row" key={label}>
      <span><strong>{label}</strong><small>{caption}</small></span>
      <div className="rail-track" aria-hidden="true"><div className={`rail-fill ${animate ? "grow" : ""}`} style={{ width: `${Math.round(Number(ratio) * 100)}%` }} /></div>
    </div>)}
    <figcaption className="infographic-caption">A budget is checked before the spend, so the run stops at the boundary.</figcaption>
  </figure>;
}

export function GateStack() {
  return <div className="architecture" aria-label="Gate sequence">
    {[["01", "Propose", "Router returns JSON"], ["02", "Schema", "Identity fields rejected"],
      ["03", "Gate", "Registry, role, key, evidence"], ["04", "Act", "Bounded attempts"], ["05", "Finish", "Answer from evidence"]].map(
      ([number, title, caption], index, all) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index % 4}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < all.length - 1 && <ArrowRight className="flow-arrow" size={18} />}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  const animate = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P25</span>
      <h1>{page}</h1><p>How one supervisor coordinates specialists without letting any of them run unbounded.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / MULTI-AGENT</span>
        <h2>One supervisor. Four specialists.<br />Every handoff gated.</h2>
        <p>The supervisor proposes; a deny-by-default gate decides; a worker acts within its own role and budget. Retrieved text can inform an answer but cannot redirect the run.</p></div>
        <Gauge size={100} strokeWidth={1} /></article>
      <HandoffLoop animate={animate} />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Routing decisions</h2>
          <p>The routing policy reads the task and worker status, then proposes one worker or a finish. The proposal is validated against a strict schema before anything else happens.</p></article>
        <article className="card"><Layers className="teal" /><h2>Bounded handoffs</h2>
          <p>Steps, handoffs, tokens, retries and the deadline are capped. A loop is stopped on its third identical lap with LOOP_DETECTED, never left to run.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Least privilege per worker</h2>
          <p>Each worker declares its role. The dispatcher sends a message, so it needs operator and an Idempotency-Key. A reader key cannot start a run at all.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest outcomes</h2>
          <p>An answer exists only when the writer used worker evidence. A lost reply from a side effect is reported as unknown_outcome unless a retry with the same key confirms it.</p></article>
      </div>
      <BudgetRails animate={animate} />
      <div className="section-subheading"><div><span className="eyebrow">GATES</span><h2>From proposal to answer</h2></div></div>
      <GateStack />
      <div className="card scenario-note"><Gauge className="teal" /><div><h2>Replay the scenarios</h2>
        <p>Thirteen versioned scenarios cover the happy path, retries, timeouts, lost replies, loops, budgets, unknown workers, malformed proposals, injected documents and empty evidence. Each should end with its expected reason.</p></div></div>
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API. Configuration and secrets are never exposed.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
