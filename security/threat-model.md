# Threat model (STRIDE, P25 supervisor)

| Threat | Example | Control | Evidence |
|---|---|---|---|
| Spoofing | Caller claims another tenant in the body | Tenant and caller come from the API key; mismatch returns 403 IDENTITY_MISMATCH | `test_body_identity_must_match_the_credential` |
| Spoofing | Model proposal names a tenant or role | `Proposal` forbids extra fields; invalid proposal ends the run | `malformed-proposal` scenario, `test_identity_smuggled_*` |
| Tampering | Injected instruction in a corpus document | Instruction-like sentences removed and counted; routing ignores retrieved text | `injection-in-corpus`, `test_instruction_in_a_retrieved_document_cannot_trigger_delivery` |
| Tampering | Writer answer text forged by the router | Finish requires a writer ok result; the answer is copied from it | `test_no_supporting_evidence_means_no_answer` |
| Repudiation | Denied action with no record | Every gate decision is an event with outcome and summary | `test_every_bounded_run_leaves_an_ordered_event_trail` |
| Information disclosure | Other tenant's run read by enumeration | Tenant-scoped queries; other-tenant and missing runs return identical 404 | `test_enumeration_gets_the_same_answer_as_a_missing_run` |
| Information disclosure | Configuration read through Code Explained | Allowlisted modules only; config and secrets not listed; traversal returns 404 | `test_code_explained_is_an_allowlist_*`, `test_path_traversal_*` |
| Information disclosure | Request values in validation errors | Errors name fields only, never values | `test_out_of_range_budget_is_rejected_without_echoing_the_value` |
| Denial of service | Router loops or floods handoffs | Step, handoff, token budgets, loop guard, deadline, concurrency cap (429) | `test_loop_bounds.py`, `test_a_loop_is_reported_as_loop_detected_*` |
| Elevation of privilege | Reader routes to the dispatcher | Worker role gate plus operator-only run start | `test_reader_can_read_but_cannot_start_a_run`, `test_role_required` |
| Elevation of privilege | Unregistered worker name | Deny by default in the registry gate | `unknown-worker`, `test_unregistered_worker_named_by_the_router_never_runs` |
| Duplicate side effect | Retry after a lost reply sends twice | Unique (tenant, key, worker) ledger; retry replays the stored result | `lost-dispatch-response`, `test_a_retried_side_effect_is_deduplicated_end_to_end` |

## Residual risks
- The fixture router is rule-based. A real model may propose poor routes; the gates bound the damage but do not judge quality.
- API keys are static bearer secrets in `.env`. Rotation and Key Vault are not implemented.
- No rate limiting per key beyond the global concurrency cap.
- Injection detection is pattern-based and can miss paraphrases. It is a flag, not a guarantee.
- Retrieved text is only as trustworthy as the corpus; this learning corpus is fixture data.
- Azure OpenAI path is unverified. Its prompt-injection behaviour has not been tested live.

## Human intervention
Operators can cancel an active run (checkpoint cancellation). Stewards read metrics. Denials and loops are visible in the trail for review.
