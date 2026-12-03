import type { EventKind, Reason, Run, RunEvent } from "./types";

export type Tone = "ok" | "warn" | "danger" | "idle";
export type Meter = { key: string; label: string; used: number; limit: number; unit: string; ratio: number; tone: Tone };

export const WORKER_NAMES = ["researcher", "analyst", "writer", "dispatcher"] as const;
export const GRAPH_NODES = ["supervisor", "authorize", "worker", "finish"] as const;
export type GraphNode = (typeof GRAPH_NODES)[number];

const REASON_LABELS: Record<Reason, string> = {
  completed: "Completed",
  budget_exhausted: "Budget exhausted",
  loop_detected: "Loop detected",
  timed_out: "Deadline exceeded",
  cancelled: "Cancelled",
  policy_denied: "Policy denied",
  dependency_failed: "Dependency failed",
  unknown_outcome: "Unknown remote outcome",
  validation_failed: "Proposal invalid",
  internal_failure: "Internal failure",
};

export const KIND_LABELS: Record<EventKind, string> = {
  route: "Route",
  policy: "Gate",
  handoff: "Handoff",
  worker: "Worker",
  guard: "Guard",
  finish: "Finish",
};

export function formatStatus(status: string): string {
  return status.replace(/_/g, " ");
}

export function formatReason(reason: string | null): string {
  if (!reason) return "In progress";
  return REASON_LABELS[reason as Reason] ?? reason.replace(/_/g, " ");
}

export function formatMs(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`;
}

export function meterRatio(used: number, limit: number): number {
  if (limit <= 0) return 0;
  return Math.min(1, Math.max(0, used / limit));
}

export function meterTone(ratio: number, active: boolean): Tone {
  if (ratio >= 1) return "danger";
  if (ratio >= 0.75) return "warn";
  return active ? "ok" : "idle";
}

/** Budget meters for one run. A meter at 100 percent means that budget is spent. */
export function budgetMeters(run: Run, active: boolean): Meter[] {
  const { limits, usage } = run;
  const rows: Omit<Meter, "ratio" | "tone">[] = [
    { key: "steps", label: "Steps", used: usage.steps, limit: limits.step_budget, unit: "decisions" },
    { key: "handoffs", label: "Handoffs", used: usage.handoffs, limit: limits.handoff_budget, unit: "handoffs" },
    { key: "tokens", label: "Tokens", used: usage.tokens_in + usage.tokens_out, limit: limits.token_budget, unit: "tokens" },
    { key: "retries", label: "Retries", used: usage.retries, limit: limits.max_retries * Math.max(1, limits.handoff_budget), unit: "retries" },
    { key: "deadline", label: "Deadline", used: usage.elapsed_ms, limit: limits.deadline_seconds * 1000, unit: "ms" },
  ];
  return rows.map((row) => {
    const ratio = meterRatio(row.used, row.limit);
    return { ...row, ratio, tone: meterTone(ratio, active) };
  });
}

/** What the graph should show right now, derived only from the ordered event trail. */
export type GraphView = {
  activeNode: GraphNode | null;
  activeWorker: string | null;
  visitedWorkers: string[];
  deniedNodes: GraphNode[];
  failedWorkers: string[];
  handoffEdges: number;
};

export function graphView(run: Pick<Run, "status"> | null, events: RunEvent[]): GraphView {
  const view: GraphView = { activeNode: null, activeWorker: null, visitedWorkers: [], deniedNodes: [],
    failedWorkers: [], handoffEdges: 0 };
  if (!run) return view;
  for (const event of events) {
    if (event.kind === "handoff") { view.handoffEdges += 1; view.activeWorker = event.subject; }
    if (event.kind === "worker" && !view.visitedWorkers.includes(event.subject)) view.visitedWorkers.push(event.subject);
    if (event.kind === "worker" && ["error", "timeout", "unknown"].includes(event.outcome)) view.failedWorkers.push(event.subject);
    if (event.outcome === "denied") {
      const node: GraphNode = event.kind === "route" || event.kind === "policy" ? "authorize" : event.kind === "guard" ? "supervisor" : "finish";
      if (!view.deniedNodes.includes(node)) view.deniedNodes.push(node);
    }
  }
  const last = events[events.length - 1];
  if (!last) {
    view.activeNode = run.status === "queued" || run.status === "running" ? "supervisor" : null;
    return view;
  }
  switch (last.kind) {
    case "route": view.activeNode = last.outcome === "proposed" ? "authorize" : "finish"; break;
    case "policy": view.activeNode = last.outcome === "allowed" ? "worker" : "finish"; break;
    case "handoff": view.activeNode = "worker"; break;
    case "worker":
      view.activeNode = last.outcome === "ok" ? "supervisor" : last.outcome === "retried" || last.outcome === "timeout" ? "worker" : "finish";
      break;
    case "guard": view.activeNode = "finish"; break;
    case "finish": view.activeNode = null; break;
  }
  if (run.status === "completed" || run.status === "failed") view.activeNode = null;
  if (!(run.status === "queued" || run.status === "running")) view.activeWorker = null;
  return view;
}

export function describeOutcome(run: Pick<Run, "status" | "termination_reason" | "error_code" | "answer">): string {
  if (run.status === "queued") return "Queued. The supervisor starts it in the background.";
  if (run.status === "running") return "Running. Each decision, gate and handoff appears as it happens.";
  if (run.termination_reason === "completed") return "Completed. The answer was written from worker evidence and cites it.";
  const code = run.error_code ? ` (${run.error_code})` : "";
  return `${formatReason(run.termination_reason)}${code}. The run stopped at a recorded boundary.`;
}

export function validateTask(task: string): string | null {
  const trimmed = task.trim();
  if (trimmed.length < 3) return "Enter a task of at least 3 characters.";
  if (trimmed.length > 500) return "Tasks are limited to 500 characters.";
  return null;
}

export function validatePurpose(purpose: string): string | null {
  if (purpose.trim().length < 5) return "Give a purpose of at least 5 characters.";
  if (purpose.length > 200) return "Purposes are limited to 200 characters.";
  return null;
}

export function inRange(value: number, min: number, max: number): boolean {
  return Number.isFinite(value) && value >= min && value <= max;
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}

/** Groups worker outputs for display. Output stays untrusted text; it is never rendered as markup. */
export function outputsByWorker(run: Pick<Run, "evidence">): Record<string, Run["evidence"]> {
  const grouped: Record<string, Run["evidence"]> = {};
  for (const item of run.evidence) (grouped[item.worker] ??= []).push(item);
  return grouped;
}
