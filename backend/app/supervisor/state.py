"""Shared graph state. Nodes return partial updates; the terminal record is set once and never changed."""

from typing import Any, TypedDict


class SupervisorState(TypedDict, total=False):
    run_id: str
    tenant_id: str
    caller_id: str
    role: str
    purpose: str
    task: str
    scenario_name: str
    scenario: dict[str, Any]
    idempotency_key: str | None
    limits: dict[str, Any]
    usage: dict[str, Any]
    started: float
    deadline: float
    seq: int
    next: str
    pending: dict[str, Any] | None
    route_path: list[str]
    history: list[str]
    evidence: list[dict[str, Any]]
    last_worker: str | None
    last_status: str | None
    fault_counts: dict[str, int]
    answer: str | None
    citations: list[str]
    terminal: dict[str, Any] | None


def terminal(reason: str, error_code: str | None, message: str) -> dict[str, Any]:
    return {"reason": reason, "error_code": error_code, "message": message}
