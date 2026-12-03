# ADR 0001: Supervisor proposes, gates decide, handoffs are bounded

Status: accepted (learning slice).

## Context
A supervisor that lets a model choose any worker, with any input, for any number of turns can call a
side-effecting worker by accident, loop, or let retrieved text redirect the run.

## Decision
1. The router only proposes a `Proposal` (action, worker, instruction, reason). The schema rejects identity fields.
2. Every proposal passes a deny-by-default gate: registered worker, caller role, Idempotency-Key for side effects,
   evidence before the writer, and the loop guard (a third identical handoff is refused).
3. Steps, handoffs, tokens, retries and the deadline are checked before the spend, and each stop records a reason.
4. The answer text comes from the writer, never from the router. Finish without writer evidence is refused.
5. The fixture router (default) applies a deterministic routing policy that does not read retrieved text.

## Consequences
- Tests can exercise every route, gate and bound offline and repeatably.
- A stronger model can replace the router without changing the gates.
- Each worker is a separate file with its own privilege, so a privilege review reads one file per worker.
- Trade-off: rule-based routing is less flexible than a model choosing freely. The Azure adapter is the path to that, and it is not verified live here.
