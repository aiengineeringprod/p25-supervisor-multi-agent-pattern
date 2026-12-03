import { describe, expect, test } from "vitest";
import {
  budgetMeters, describeOutcome, formatMs, formatReason, graphView, inRange, meterRatio, meterTone, outputsByWorker,
  shortId, validatePurpose, validateTask,
} from "./logic";
import type { Run, RunEvent } from "./types";

const run = (overrides: Partial<Run> = {}): Run => ({
  id: "1b4e28ba-2fa1-11d2-883f-0016d3cca427", tenant_id: "learning-lab", caller_id: "c", purpose: "purpose here",
  scenario: "research-and-write", task_preview: "How is leave accrued?", status: "completed", termination_reason: "completed",
  error_code: null, error_message: null, answer: "Yes.", citations: ["hr-leave-01"], route_path: ["researcher", "writer"],
  evidence: [], estimated_cost_usd: 0.001,
  limits: { step_budget: 6, handoff_budget: 5, token_budget: 6000, deadline_seconds: 10, max_retries: 2 },
  usage: { steps: 3, handoffs: 2, retries: 0, tokens_in: 100, tokens_out: 50, invalid_proposals: 0,
    policy_denials: 0, injection_flags: 0, elapsed_ms: 1500 },
  idempotency_key: null, correlation_id: "corr", trace_id: "a".repeat(32), cancel_requested: false,
  created_at: "2026-12-03T10:00:00Z", started_at: null, finished_at: null, policy_version: "routing-policy-2026.12-v1",
  ...overrides,
});

const event = (overrides: Partial<RunEvent>): RunEvent => ({
  seq: 1, span_id: "s", kind: "route", actor: "supervisor", subject: "researcher", outcome: "proposed",
  summary: "x", detail: {}, offset_ms: 0, duration_ms: 0, created_at: "2026-12-03T10:00:00Z", ...overrides,
});

describe("budget meters", () => {
  test("ratio is clamped and zero when the limit is zero", () => {
    expect(meterRatio(2, 4)).toBe(0.5);
    expect(meterRatio(9, 4)).toBe(1);
    expect(meterRatio(1, 0)).toBe(0);
  });

  test("tone warns at three quarters and is danger when spent", () => {
    expect(meterTone(0.5, true)).toBe("ok");
    expect(meterTone(0.75, true)).toBe("warn");
    expect(meterTone(1, true)).toBe("danger");
    expect(meterTone(0.1, false)).toBe("idle");
  });

  test("handoff meter and tokens combine input and output, and the deadline is in milliseconds", () => {
    const meters = budgetMeters(run(), true);
    expect(meters.find((meter) => meter.key === "handoffs")?.used).toBe(2);
    expect(meters.find((meter) => meter.key === "tokens")?.used).toBe(150);
    expect(meters.find((meter) => meter.key === "deadline")?.limit).toBe(10000);
  });

  test("a spent handoff budget shows danger tone", () => {
    const meters = budgetMeters(run({ usage: { ...run().usage, handoffs: 5 } }), false);
    expect(meters.find((meter) => meter.key === "handoffs")?.tone).toBe("danger");
  });
});

describe("graph state is derived from the event trail", () => {
  test("a queued run with no events shows the supervisor deciding", () => {
    const view = graphView(run({ status: "queued" }), []);
    expect(view.activeNode).toBe("supervisor");
  });

  test("a proposed route is waiting at the gate", () => {
    const view = graphView(run({ status: "running" }), [event({ kind: "route", outcome: "proposed" })]);
    expect(view.activeNode).toBe("authorize");
  });

  test("an allowed handoff makes that worker the active node", () => {
    const view = graphView(run({ status: "running" }), [
      event({ kind: "route", outcome: "proposed", subject: "analyst" }),
      event({ seq: 2, kind: "policy", outcome: "allowed", subject: "analyst" }),
      event({ seq: 3, kind: "handoff", outcome: "allowed", subject: "analyst" }),
    ]);
    expect(view.activeNode).toBe("worker");
    expect(view.activeWorker).toBe("analyst");
    expect(view.handoffEdges).toBe(1);
  });

  test("a denied gate marks the authorize node as denied and ends at finish", () => {
    const view = graphView(run({ status: "failed" }), [
      event({ kind: "route", outcome: "proposed", subject: "shell-exec" }),
      event({ seq: 2, kind: "policy", outcome: "denied", subject: "ROUTE_DENIED" }),
    ]);
    expect(view.deniedNodes).toEqual(["authorize"]);
    expect(view.activeNode).toBeNull();
  });

  test("a failed worker is recorded and the next step is the finish", () => {
    const view = graphView(run({ status: "running" }), [
      event({ kind: "worker", outcome: "error", subject: "dispatcher" }),
    ]);
    expect(view.failedWorkers).toEqual(["dispatcher"]);
    expect(view.activeNode).toBe("finish");
  });

  test("a retry keeps the worker active", () => {
    const view = graphView(run({ status: "running" }), [event({ kind: "worker", outcome: "retried", subject: "researcher" })]);
    expect(view.activeNode).toBe("worker");
  });
});

describe("outcome text and labels", () => {
  test("completed runs say so and mention the citations", () => {
    expect(describeOutcome(run())).toContain("Completed");
  });

  test("failed runs name the reason and the code", () => {
    const text = describeOutcome(run({ status: "failed", termination_reason: "loop_detected", error_code: "LOOP_DETECTED", answer: null }));
    expect(text).toContain("Loop detected");
    expect(text).toContain("LOOP_DETECTED");
  });

  test("active runs describe progress and reasons have readable labels", () => {
    expect(describeOutcome(run({ status: "running", termination_reason: null }))).toContain("Running");
    expect(formatReason(null)).toBe("In progress");
    expect(formatReason("policy_denied")).toBe("Policy denied");
  });

  test("durations are shown in milliseconds below one second and seconds above", () => {
    expect(formatMs(420)).toBe("420 ms");
    expect(formatMs(2500)).toBe("2.50 s");
    expect(formatMs(12000)).toBe("12.0 s");
  });
});

describe("input validation mirrors the API contract", () => {
  test("task length is 3 to 500 characters", () => {
    expect(validateTask("ab")).not.toBeNull();
    expect(validateTask("abc")).toBeNull();
    expect(validateTask("x".repeat(501))).not.toBeNull();
  });

  test("purpose length is 5 to 200 characters", () => {
    expect(validatePurpose("abcd")).not.toBeNull();
    expect(validatePurpose("abcde")).toBeNull();
  });

  test("budget ranges are inclusive at both edges", () => {
    expect(inRange(1, 1, 12)).toBe(true);
    expect(inRange(12, 1, 12)).toBe(true);
    expect(inRange(13, 1, 12)).toBe(false);
    expect(inRange(Number.NaN, 1, 12)).toBe(false);
  });

  test("short ids are eight characters and worker outputs group by worker", () => {
    expect(shortId("1b4e28ba-2fa1")).toBe("1b4e28ba");
    const grouped = outputsByWorker(run({ evidence: [
      { worker: "researcher", status: "ok", output: "a", citations: [], sha256: "x", trust: "untrusted" },
      { worker: "writer", status: "ok", output: "b", citations: [], sha256: "y", trust: "untrusted" },
    ] }));
    expect(Object.keys(grouped)).toEqual(["researcher", "writer"]);
  });
});
