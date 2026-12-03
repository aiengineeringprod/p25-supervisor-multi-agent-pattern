"""Authorization gates for supervisor decisions. Pure functions, so every rule is unit-testable.

Deny by default: a route is allowed only when the worker is registered, the caller's role grants it, the side-effect
key is present, required evidence exists and the same handoff has not repeated too often.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..contracts import role_at_least
from ..workers.base import WorkerSpec

MAX_IDENTICAL_HANDOFFS = 2
RESERVE_TOKENS = 300


@dataclass(frozen=True)
class Decision:
    code: str
    reason: str  # a TerminationReason value
    message: str


def signature(worker: str, instruction: str) -> str:
    return f"{worker}:{hashlib.sha256(instruction.encode()).hexdigest()[:16]}"


def evaluate_route(
    *,
    worker: str,
    registry: Mapping[str, WorkerSpec],
    principal_role: str,
    idempotency_key: str | None,
    evidence: list[dict[str, Any]],
    history: list[str],
    instruction: str,
) -> Decision | None:
    spec = registry.get(worker)
    if spec is None:
        return Decision("ROUTE_DENIED", "policy_denied", "The router proposed a worker that is not registered.")
    if not role_at_least(principal_role, spec.required_role):
        return Decision("ROLE_REQUIRED", "policy_denied", f"Worker {worker} needs role {spec.required_role}.")
    if spec.requires_idempotency_key and not idempotency_key:
        return Decision(
            "IDEMPOTENCY_KEY_REQUIRED",
            "policy_denied",
            f"Worker {worker} has a side effect and needs an Idempotency-Key.",
        )
    if spec.requires_evidence and not any(item["status"] == "ok" for item in evidence):
        return Decision("EVIDENCE_REQUIRED", "policy_denied", f"Worker {worker} needs evidence before it runs.")
    if history.count(signature(worker, instruction)) >= MAX_IDENTICAL_HANDOFFS:
        return Decision("LOOP_DETECTED", "loop_detected", f"The same handoff to {worker} repeated too often.")
    return None


def evaluate_finish(evidence: list[dict[str, Any]]) -> Decision | None:
    """An answer may finish the run only if a writer produced it from evidence. Model text is never used directly."""
    if any(item["worker"] == "writer" and item["status"] == "ok" for item in evidence):
        return None
    return Decision(
        "FINISH_WITHOUT_ANSWER",
        "policy_denied",
        "No supported answer: the workers did not produce evidence the writer could use.",
    )
