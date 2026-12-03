"""Provider-neutral router interface. A router only proposes; the supervisor validates and the gates decide."""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class RouteRequest:
    task: str
    purpose: str
    step_index: int
    workers: list[str]
    # Each item: worker name, status and citations only. Worker text is never sent to the router as instructions.
    evidence: list[dict[str, Any]] = field(default_factory=list)
    last_worker: str | None = None
    last_status: str | None = None


@dataclass(frozen=True)
class RouteResult:
    proposal: dict[str, Any]
    tokens_in: int
    tokens_out: int


class Router(Protocol):
    name: str

    async def propose(self, scenario: dict[str, Any], request: RouteRequest) -> RouteResult: ...
