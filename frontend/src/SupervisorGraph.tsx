import { ArrowRight } from "lucide-react";
import { GRAPH_NODES, WORKER_NAMES, graphView } from "./logic";
import type { GraphView } from "./logic";
import type { Run, RunEvent } from "./types";

type Props = { run: Run | null; events: RunEvent[]; animate: boolean };

const WORKER_POS: Record<string, { x: number; y: number }> = {
  researcher: { x: 560, y: 52 },
  analyst: { x: 560, y: 124 },
  writer: { x: 560, y: 196 },
  dispatcher: { x: 560, y: 268 },
};
const WORKER_ROLE: Record<string, string> = {
  researcher: "reader", analyst: "reader", writer: "reader", dispatcher: "operator, side effect",
};

function nodeClass(base: string, view: GraphView, node: string, done: boolean): string {
  const classes = [base];
  if (view.activeNode === node) classes.push("is-active");
  if (view.deniedNodes.includes(node as never)) classes.push("is-denied");
  if (done && view.activeNode !== node) classes.push("is-visited");
  return classes.join(" ");
}

function workerClass(name: string, view: GraphView): string {
  const classes = ["sg-node", "sg-worker"];
  if (view.activeNode === "worker" && view.activeWorker === name) classes.push("is-active");
  if (view.failedWorkers.includes(name)) classes.push("is-failed");
  else if (view.visitedWorkers.includes(name)) classes.push("is-visited");
  return classes.join(" ");
}

function edgeClass(live: boolean, visited: boolean): string {
  return ["sg-edge", live ? "is-live" : "", visited ? "is-visited" : ""].filter(Boolean).join(" ");
}

/** Animated supervisor graph. Every highlight is derived from the ordered event trail, never guessed. */
export default function SupervisorGraph({ run, events, animate }: Props) {
  const view = graphView(run, events);
  const finished = run ? run.status === "completed" || run.status === "failed" : false;
  const routed = view.visitedWorkers.length > 0;
  const activeWorker = view.activeWorker && WORKER_NAMES.includes(view.activeWorker as never) ? view.activeWorker : null;
  const caption = !run ? "Start a run to watch the supervisor decide."
    : view.activeNode === "supervisor" ? "Supervisor is deciding the next step."
    : view.activeNode === "authorize" ? "Gate is checking the proposal against policy."
    : view.activeNode === "worker" ? `Handoff to ${activeWorker ?? "a worker"} is running.`
    : view.activeNode === "finish" ? "Run is ending at a recorded reason."
    : "No active step.";

  return <figure className={`supervisor-graph ${animate ? "" : "static"}`} aria-label="Supervisor graph with live routing state">
    <svg viewBox="0 0 760 340" role="img" aria-describedby="sg-caption">
      <defs>
        <marker id="sg-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0 0 L10 5 L0 10 z" className="sg-arrowhead" />
        </marker>
      </defs>
      <path className={edgeClass(view.activeNode === "authorize", routed || view.activeNode === "authorize")} d="M170 150 L226 150" markerEnd="url(#sg-arrow)" />
      {WORKER_NAMES.map((name) => {
        const pos = WORKER_POS[name];
        const live = view.activeNode === "worker" && view.activeWorker === name;
        return <path key={name} className={edgeClass(live, view.visitedWorkers.includes(name))}
          d={`M374 150 C 440 150, 460 ${pos.y + 22}, ${pos.x - 90} ${pos.y + 22}`} markerEnd="url(#sg-arrow)" />;
      })}
      <path className={edgeClass(view.activeNode === "supervisor" && view.handoffEdges > 0, view.handoffEdges > 0)}
        d="M560 300 L560 320 L120 320 L120 200" markerEnd="url(#sg-arrow)" />
      <path className={edgeClass(view.activeNode === "finish", finished)} d="M120 200 L120 268" markerEnd="url(#sg-arrow)" />

      <g className={nodeClass("sg-node", view, "supervisor", routed || finished)} transform="translate(40 120)">
        <rect width="130" height="60" rx="14" />
        <text x="65" y="26" textAnchor="middle" className="sg-title">Supervisor</text>
        <text x="65" y="45" textAnchor="middle" className="sg-sub">{view.handoffEdges} handoffs</text>
      </g>
      <g className={nodeClass("sg-node", view, "authorize", view.handoffEdges > 0)} transform="translate(226 120)">
        <rect width="148" height="60" rx="14" />
        <text x="74" y="26" textAnchor="middle" className="sg-title">Gate</text>
        <text x="74" y="45" textAnchor="middle" className="sg-sub">deny by default</text>
      </g>
      {WORKER_NAMES.map((name) => {
        const pos = WORKER_POS[name];
        return <g key={name} className={workerClass(name, view)} transform={`translate(${pos.x - 90} ${pos.y})`}>
          <rect width="180" height="48" rx="12" />
          <text x="14" y="20" className="sg-title">{name}</text>
          <text x="14" y="37" className="sg-sub">{WORKER_ROLE[name]}</text>
        </g>;
      })}
      <g className={nodeClass("sg-node", view, "finish", finished)} transform="translate(40 268)">
        <rect width="160" height="48" rx="12" />
        <text x="80" y="20" textAnchor="middle" className="sg-title">{run?.termination_reason ? run.termination_reason.replace(/_/g, " ") : "Finish"}</text>
        <text x="80" y="37" textAnchor="middle" className="sg-sub">recorded reason</text>
      </g>
      <text x="40" y="104" className="sg-label">SUPERVISOR</text>
      <text x="226" y="104" className="sg-label">POLICY GATE</text>
      <text x="470" y="26" className="sg-label">WORKERS</text>
    </svg>
    <figcaption id="sg-caption" className="sg-caption" aria-live="polite">{caption}</figcaption>
    <ol className="sg-legend" aria-label="Graph legend">
      {GRAPH_NODES.map((node) => <li key={node}><ArrowRight size={12} /> {node}</li>)}
      <li><span className="sg-dot is-active" /> active</li>
      <li><span className="sg-dot is-visited" /> visited</li>
      <li><span className="sg-dot is-denied" /> denied</li>
      <li><span className="sg-dot is-failed" /> failed</li>
    </ol>
  </figure>;
}
