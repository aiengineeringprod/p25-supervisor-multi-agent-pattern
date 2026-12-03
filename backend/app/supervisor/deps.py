"""Dependencies shared by every node of one graph. Built once per application and reused."""

from dataclasses import dataclass
from typing import Any, Protocol

from ..providers.base import Router


class EventSink(Protocol):
    """Where events, cancellation and side-effect records go. The database store and the test memory sink both fit."""

    async def add_event(self, run_id: str, event: dict[str, Any]) -> None: ...
    async def is_cancel_requested(self, run_id: str) -> bool: ...
    async def record_side_effect(
        self, tenant_id: str, key: str, worker: str, result: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]: ...


@dataclass(frozen=True)
class SupervisorDeps:
    sink: EventSink
    router: Router
    registry: dict[str, Any]
    attempt_timeout_seconds: float = 2.0
    backoff_base_seconds: float = 0.05
    fault_injection: bool = True
