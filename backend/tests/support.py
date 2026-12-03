"""In-memory sink and state builder for graph-level tests. No database is needed for these."""

import time
from collections import defaultdict
from typing import Any
from uuid import uuid4

from app.contracts import BudgetLimits, BudgetUsage
from app.fixtures import load_json
from app.providers.fixture import FixtureRouter
from app.supervisor.deps import SupervisorDeps
from app.supervisor.graph import RECURSION_LIMIT, build_graph
from app.workers import WORKERS


class MemorySink:
    def __init__(self) -> None:
        self.events: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.cancel = False
        self.ledger: dict[tuple[str, str, str], dict[str, Any]] = {}

    async def add_event(self, run_id: str, event: dict[str, Any]) -> None:
        self.events[run_id].append(event)

    async def is_cancel_requested(self, run_id: str) -> bool:
        return self.cancel

    async def record_side_effect(self, tenant_id, key, worker, result):
        slot = (tenant_id, key, worker)
        if slot in self.ledger:
            return self.ledger[slot], False
        self.ledger[slot] = result
        return result, True


def make_deps(sink: MemorySink | None = None, router=None, **overrides) -> SupervisorDeps:
    settings = {"attempt_timeout_seconds": 0.05, "backoff_base_seconds": 0.001, "fault_injection": True}
    settings.update(overrides)
    return SupervisorDeps(sink=sink or MemorySink(), router=router or FixtureRouter(), registry=WORKERS, **settings)


def make_state(
    *,
    task: str,
    scenario: str = "research-and-write",
    role: str = "operator",
    key: str | None = None,
    step_budget: int = 6,
    handoff_budget: int = 5,
    token_budget: int = 6000,
    max_retries: int = 2,
    deadline_seconds: float = 10.0,
) -> dict[str, Any]:
    limits = BudgetLimits(
        step_budget=step_budget,
        handoff_budget=handoff_budget,
        token_budget=token_budget,
        deadline_seconds=deadline_seconds,
        max_retries=max_retries,
    )
    now = time.monotonic()
    return {
        "run_id": str(uuid4()),
        "tenant_id": "unit-tenant",
        "caller_id": "unit-operator",
        "role": role,
        "purpose": "Answer a leave-policy question",
        "task": task,
        "scenario_name": scenario,
        "scenario": load_json("scenarios.json")["scenarios"][scenario],
        "idempotency_key": key,
        "limits": limits.model_dump(),
        "usage": BudgetUsage().model_dump(),
        "started": now,
        "deadline": now + deadline_seconds,
        "seq": 0,
        "next": "supervisor",
        "pending": None,
        "route_path": [],
        "history": [],
        "evidence": [],
        "last_worker": None,
        "last_status": None,
        "fault_counts": {},
        "answer": None,
        "citations": [],
        "terminal": None,
    }


async def run_graph(state: dict[str, Any], deps: SupervisorDeps) -> dict[str, Any]:
    graph = build_graph(deps)
    return await graph.ainvoke(state, {"recursion_limit": RECURSION_LIMIT})
