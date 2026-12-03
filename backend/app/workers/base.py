"""Worker contract. A worker is a narrow specialist: it receives an instruction and returns output, never routing."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


class SideEffectLedger(Protocol):
    async def record_side_effect(
        self, tenant_id: str, key: str, worker: str, result: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]: ...


@dataclass(frozen=True)
class WorkerContext:
    task: str
    instruction: str
    evidence: list[dict[str, Any]]
    scenario: dict[str, Any]
    tenant_id: str
    idempotency_key: str | None = None
    ledger: SideEffectLedger | None = None


@dataclass(frozen=True)
class WorkerOutput:
    status: Literal["ok", "needs_more_evidence", "no_evidence"]
    output: str
    citations: list[str] = field(default_factory=list)
    flagged: int = 0


WorkerFn = Callable[[WorkerContext], Awaitable[WorkerOutput]]


@dataclass(frozen=True)
class WorkerSpec:
    name: str
    description: str
    required_role: str
    side_effect: bool
    requires_idempotency_key: bool
    requires_evidence: bool
    run: WorkerFn
