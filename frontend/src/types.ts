export type Role = "reader" | "operator" | "steward";
export type RunStatus = "queued" | "running" | "completed" | "failed";
export type Reason =
  | "completed" | "budget_exhausted" | "loop_detected" | "timed_out" | "cancelled" | "policy_denied"
  | "dependency_failed" | "unknown_outcome" | "validation_failed" | "internal_failure";
export type EventKind = "route" | "policy" | "handoff" | "worker" | "guard" | "finish";
export type EventOutcome = "proposed" | "allowed" | "denied" | "ok" | "retried" | "timeout" | "error" | "unknown" | "recorded";

export type Session = {
  tenant_id: string; caller_id: string; role: Role; provider: string;
  fault_injection: boolean; policy_version: string; api_version: string;
};
export type Limits = {
  step_budget: number; handoff_budget: number; token_budget: number; deadline_seconds: number; max_retries: number;
};
export type Usage = {
  steps: number; handoffs: number; retries: number; tokens_in: number; tokens_out: number;
  invalid_proposals: number; policy_denials: number; injection_flags: number; elapsed_ms: number;
};
export type Evidence = {
  worker: string; status: "ok" | "needs_more_evidence" | "no_evidence"; output: string;
  citations: string[]; sha256: string; trust: "untrusted";
};
export type Run = {
  id: string; tenant_id: string; caller_id: string; purpose: string; scenario: string; task_preview: string;
  status: RunStatus; termination_reason: Reason | null; error_code: string | null; error_message: string | null;
  answer: string | null; citations: string[]; route_path: string[]; evidence: Evidence[]; limits: Limits; usage: Usage;
  estimated_cost_usd: number; idempotency_key: string | null; correlation_id: string; trace_id: string;
  cancel_requested: boolean; created_at: string; started_at: string | null; finished_at: string | null; policy_version: string;
};
export type RunEvent = {
  seq: number; span_id: string; kind: EventKind; actor: string; subject: string; outcome: EventOutcome;
  summary: string; detail: Record<string, unknown>; offset_ms: number; duration_ms: number; created_at: string;
};
export type WorkerInfo = {
  name: string; description: string; required_role: Role; side_effect: boolean;
  requires_idempotency_key: boolean; requires_evidence: boolean;
};
export type ScenarioInfo = {
  name: string; version: string; description: string; sample_task: string; expected_reason: Reason; scripted_router: boolean;
};
export type OpsSummary = {
  window: string; runs_total: number; runs_running: number; by_reason: Record<string, number>;
  latency_ms: { p50: number; p95: number; p99: number }; handoffs: number; worker_retries: number;
  policy_denials: number; loop_detections: number; injection_flags: number; tokens_total: number; estimated_cost_usd: number;
};
export type ApiOperation = { path: string; method: string; summary: string };

export const isActive = (run: Pick<Run, "status">): boolean => run.status === "queued" || run.status === "running";
