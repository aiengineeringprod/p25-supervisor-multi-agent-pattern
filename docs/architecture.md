# Architecture

One supervisor routes each task to one of four specialist workers. Every decision passes through the same
path, and every step is recorded as an ordered event.

```text
            +------------------+
 task ----> | supervisor node  |  checkpoint (cancel, deadline), step + token budgets
            | router proposes  |  -> Proposal schema (identity fields rejected)
            +--------+---------+
                     | route (worker, instruction)  or  finish
                     v
            +------------------+
            | authorize node   |  deny by default: registry, role, Idempotency-Key,
            | gate             |  evidence, loop guard, handoff budget
            +--------+---------+
                     | allowed handoff
                     v
            +------------------+
            | worker node      |  per-attempt timeout, bounded retries, backoff
            | researcher |     |  faults from scenario (test only)
            | analyst | writer |
            | dispatcher       |  side effect: deduplicated by (tenant, key, worker)
            +--------+---------+
                     | ok -> back to supervisor
                     v
            finish node  -> run status + termination reason (single terminal record)
```

## Components

| Concern | File |
|---|---|
| LangGraph wiring | `backend/app/supervisor/graph.py` |
| Supervisor and worker nodes | `backend/app/supervisor/nodes.py` |
| Gates (pure functions) | `backend/app/supervisor/gates.py` |
| Routing policy (fixture router rules) | `backend/app/supervisor/routing_policy.py` |
| Run execution and hard deadline | `backend/app/supervisor/runner.py` |
| Researcher / analyst / writer / dispatcher | `backend/app/workers/*.py`, one file each |
| Model adapters (fixture default, Azure optional) | `backend/app/providers/` |
| Untrusted-content sanitiser | `backend/app/untrusted.py` |
| Persistence (runs, events, side effects) | `backend/app/store.py`, `backend/app/db.py` |
| HTTP contract | `backend/app/main.py`, `backend/app/contracts.py` |

## Budgets and bounds

| Bound | Default (max) | Enforced at | Terminal reason |
|---|---|---|---|
| Steps (supervisor decisions) | 6 (12) | supervisor node, before the router call | `budget_exhausted` / `STEP_BUDGET_EXHAUSTED` |
| Handoffs (worker dispatches) | 5 (8) | authorize node, before the worker runs | `budget_exhausted` / `HANDOFF_BUDGET_EXHAUSTED` |
| Tokens (router) | 6000 (20000), 300 reserve | supervisor node | `budget_exhausted` / `TOKEN_BUDGET_EXHAUSTED` |
| Identical handoffs | 2 repeats allowed | authorize node | `loop_detected` / `LOOP_DETECTED` |
| Retries per handoff | 2 (3) | worker node | `dependency_failed` or `unknown_outcome` |
| Deadline | 10 s (30 s) | every node, plus a hard guard of deadline + 1 s | `timed_out` / `DEADLINE_EXCEEDED` |
| LangGraph recursion limit | 100 | graph (safety net only) | `internal_failure` |

## Data

- `runs_v1`: one row per run, with limits, usage, route path, evidence (worker outputs), answer and termination.
- `run_events_v1`: ordered events (`seq` is unique per run): route, policy, handoff, worker, guard, finish.
- `side_effects_v1`: one result per (tenant, idempotency key, worker).

Every query is tenant-scoped. A run from another tenant returns the same 404 as a missing run.

## Observability

- `GET /api/v1/runs/{id}/events` is the queryable trace and audit trail.
- `GET /api/v1/ops/summary` gives 24-hour percentiles, handoffs, retries, denials and loop detections.
- `GET /metrics` (steward only) exposes Prometheus counters: `p25_runs`, `p25_handoffs`, `p25_policy_denials`,
  `p25_loop_detections`, `p25_injection_flags`, `p25_supervisor_tokens`, and a run latency histogram.
- OpenTelemetry spans per node are created; they export only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (not enabled in compose).

## Deferred

- No checkpointer: a restart marks queued and running runs as failed (`RUN_INTERRUPTED`), as p03 does.
- No MCP server or client. The PRD does not need one; the workers are in-process.
- No A2A agent cards; the worker specs in `workers/__init__.py` play that role for this slice.
- Azure OpenAI router is implemented behind the protocol but not verified live.
