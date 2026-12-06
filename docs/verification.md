# Verification

## Current fixture container release (2026-12-06)

The isolated Compose runner passed configuration, image builds, service readiness,
HTTP/OpenAPI/Swagger smoke checks, **94 backend, 22 frontend and 2 browser tests**,
with no skipped tests and successful owned-stack cleanup. Eleven working captures
are refreshed in `docs/screenshots/` and linked from the README. The browser suite
checks supervisor runs, knowledge/API pages, seven-question grading and mobile layout.
The Knowledge Base navigation regression is covered by a component test.

Evidence: [`results.json`](../../../quality/ci-checks/p25-browser-release/results.json).
Repeat from the project root:

```bash
python3 .github/scripts/compose_ci.py --project-id p25 --browser
```

This is source-fingerprinted, fixture-only worktree evidence using temporary
credentials and databases. It is not a clean-checkout, hosted Actions, live Azure,
load benchmark or independent acceptance result. Existing databases were preserved.

## Historical native verification

Environment: macOS (Darwin), Python 3.14 venv (project targets 3.11+), Node 26, PostgreSQL 17.11 native on
TCP 55449 (database `p25_test`), API on 127.0.0.1:8225, UI on 127.0.0.1:5225 (Vite preview, proxy to 8225).

## What ran and what did not

| Item | Status |
|---|---|
| Docker Compose (`config`, `up --build -d`, `/health/ready` through compose) | **Not run.** `timeout 15 docker info` failed; Docker was not restarted, per instruction. `compose.yaml` was written but not executed. |
| Backend pytest | **94 of 94 passed** (unit 69, integration 18, adversarial 7), against PostgreSQL 17. |
| Backend ruff (`app`, `tests`) | Clean. |
| Frontend `tsc --noEmit` | **Passed.** |
| Frontend `npm run build` | **Passed.** |
| Frontend Vitest | **21 of 21 passed** (18 logic, 3 quiz), run from a colon-free mirror of the frontend folder because the workspace path contains `:`. |
| Playwright e2e | **2 of 2 passed**, against the native stack; **11 screenshots** captured. |
| Live OpenAPI export | `api/openapi.json`, 12 paths, from the running app. |
| Azure OpenAI live calls | **Not verified.** Azure not reachable. Fixture router only. |
| Azure deployment (Bicep) | **Not deployed or validated.** Reference template only. |
| Load / benchmark | **Not run.** No latency claims are made. |

## Acceptance criteria (PRD section 12) mapped to tests

| Criterion | Evidence |
|---|---|
| Setup and execution from a clean checkout with documented commands | Native path executed (README "Local development"). Compose path **not** executed. |
| API contracts and configuration are versioned | `api/openapi.json`; `API_VERSION` and `POLICY_VERSION` on runs; scenarios carry `version`. `test_catalogues_and_error_envelope_are_queryable`. |
| At least 10 positive, negative and boundary tests | Boundary: `test_budget_edges_are_inclusive`, `test_out_of_range_budgets_are_rejected`, `test_affordability_boundary_is_inclusive`, `test_the_same_handoff_is_allowed_twice_*`. Negative: `test_unknown_worker_is_denied_by_default`, `test_writer_needs_evidence_*`, `test_dispatch_without_a_key_*`. Positive: `test_happy_path_returns_*`, `test_dispatch_with_a_key_delivers_once_*`. 94 in total. |
| Authorization and tenant isolation tests pass | `test_other_tenants_cannot_see_list_cancel_or_address_a_run`, `test_enumeration_gets_the_same_answer_as_a_missing_run`, `test_reader_can_read_but_cannot_start_a_run`, `test_body_identity_must_match_the_credential`, `test_cancelling_a_finished_run_conflicts_and_a_reader_cannot_cancel`. |
| Timeout, retry and unknown-outcome behaviour demonstrated | `test_transient_failure_is_retried_within_the_limit`, `test_slow_worker_ends_as_a_dependency_failure_*`, `test_lost_dispatch_response_is_deduplicated_on_retry`, `test_lost_dispatch_response_without_retries_is_an_unknown_outcome`, `test_lost_response_without_retries_is_reported_as_unknown_not_success`. |
| Traces and operational metrics are queryable | `test_happy_path_returns_*` (ordered events), `test_ops_summary_*`, `test_metrics_are_steward_only`, `test_every_bounded_run_leaves_an_ordered_event_trail`. |
| README includes architecture, local run, test, security and troubleshooting | `README.md`, `docs/architecture.md`, `security/threat-model.md`. |
| Known limitations and deferred controls documented | `README.md` "Known limitations"; `docs/architecture.md` "Deferred"; `security/threat-model.md` residual risks. |

## PRD functional requirements (section 5)

1. Validated request with tenant, caller, purpose, correlation: `RunCreate`, identity tests above.
2. Versioned contracts: `contracts.py`, `api/openapi.json`.
3. Validation of model proposals: `test_identity_smuggled_*`, `test_malformed-proposal` scenario.
4. Deadlines, budgets, retry limits, cancellation: `test_loop_bounds.py` (step, handoff, token, loop), `test_an_expired_deadline_*`, `test_cancellation_is_honoured_*`.
5. Persisted state for idempotency and audit: `test_side_effect_records_are_unique_per_tenant_and_key`, `test_idempotent_replay_*`.
6. Structured result with reason and error codes: `RunView`, scenario regression in `test_graph_flow.py`.
7. Health and metrics: `test_health_and_openapi_documentation_are_served`, `test_metrics_are_steward_only`.
8. Deterministic fixtures and replays: `scenarios.json`, `test_every_catalogued...` via `test_graph_flow.py`.

## Required tests from the brief

- **Bounded handoffs (no infinite loops):** `backend/tests/unit/test_loop_bounds.py` (loop guard, handoff budget, step budget, token budget, runaway scenario) and `test_a_loop_is_reported_as_loop_detected_with_a_code` over HTTP.
- **Routing decisions:** `backend/tests/unit/test_routing_policy.py`, `test_gates.py`, and routing through the graph in `test_graph_flow.py`.
