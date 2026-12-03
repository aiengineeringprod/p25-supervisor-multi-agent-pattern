"""Run execution: background tasks, capacity limits, the hard deadline guard and final persistence."""

import asyncio
import hashlib
import logging
import time
from datetime import UTC, datetime
from typing import Any

from ..budget import estimate_cost_usd
from ..contracts import POLICY_VERSION, BudgetLimits, BudgetUsage, TerminationReason
from ..errors import DomainError
from ..telemetry import run_seconds, runs_finished
from .deps import SupervisorDeps
from .graph import RECURSION_LIMIT, build_graph
from .state import SupervisorState, terminal

logger = logging.getLogger("p25")
HARD_GUARD_GRACE_SECONDS = 1.0
REASON_ERROR_CODE = {
    TerminationReason.BUDGET_EXHAUSTED: "BUDGET_EXHAUSTED",
    TerminationReason.LOOP_DETECTED: "LOOP_DETECTED",
    TerminationReason.TIMED_OUT: "DEADLINE_EXCEEDED",
    TerminationReason.CANCELLED: "RUN_CANCELLED",
    TerminationReason.POLICY_DENIED: "POLICY_DENIED",
    TerminationReason.DEPENDENCY_FAILED: "DEPENDENCY_UNAVAILABLE",
    TerminationReason.UNKNOWN_OUTCOME: "UNKNOWN_REMOTE_OUTCOME",
    TerminationReason.VALIDATION_FAILED: "PROPOSAL_INVALID",
    TerminationReason.INTERNAL_FAILURE: "INTERNAL_FAILURE",
}


class SupervisorRunner:
    def __init__(self, deps: SupervisorDeps, store: Any, max_concurrent: int, cost_per_1k_usd: float):
        self.deps = deps
        self.store = store
        self.max_concurrent = max_concurrent
        self.cost_per_1k_usd = cost_per_1k_usd
        self.graph = build_graph(deps)
        self._tasks: set[asyncio.Task] = set()

    @property
    def active(self) -> int:
        return len(self._tasks)

    def submit(self, run: dict[str, Any], task_text: str, scenario: dict[str, Any]) -> None:
        if self.active >= self.max_concurrent:
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many runs are active. Retry after a run finishes.")
        task = asyncio.create_task(self._execute(run, task_text, scenario))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def cancel_all(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _execute(self, run: dict[str, Any], task_text: str, scenario: dict[str, Any]) -> None:
        run_id = run["id"]
        started = time.monotonic()
        limits = BudgetLimits(**run["limits"])
        await self.store.update_run(run_id, status="running", started_at=datetime.now(UTC))
        state: SupervisorState = {
            "run_id": run_id,
            "tenant_id": run["tenant_id"],
            "caller_id": run["caller_id"],
            "role": run["role"],
            "purpose": run["purpose"],
            "task": task_text,
            "scenario_name": run["scenario"],
            "scenario": scenario,
            "idempotency_key": run["idempotency_key"],
            "limits": limits.model_dump(),
            "usage": BudgetUsage().model_dump(),
            "started": started,
            "deadline": started + limits.deadline_seconds,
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
        try:
            async with asyncio.timeout(limits.deadline_seconds + HARD_GUARD_GRACE_SECONDS):
                async for chunk in self.graph.astream(
                    state, {"recursion_limit": RECURSION_LIMIT}, stream_mode="updates"
                ):
                    for update in chunk.values():
                        if update:
                            state.update(update)
                        await self._persist_progress(run_id, state)
            final = state.get("terminal") or terminal("internal_failure", "INTERNAL_FAILURE", "Graph ended early")
        except TimeoutError:
            final = terminal("timed_out", "DEADLINE_EXCEEDED", "The run exceeded its hard deadline guard")
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - a run must end in a recorded state, never hang
            logger.exception("run_failed run_id_hash=%s", hashlib.sha256(run_id.encode()).hexdigest()[:10])
            final = terminal("internal_failure", "INTERNAL_FAILURE", "The runtime failed unexpectedly")

        reason = TerminationReason(final["reason"])
        completed = reason == TerminationReason.COMPLETED
        usage = BudgetUsage(**state["usage"]).model_copy(
            update={"elapsed_ms": int((time.monotonic() - started) * 1000)}
        )
        error_code = None if completed else (final.get("error_code") or REASON_ERROR_CODE[reason])
        await self.store.update_run(
            run_id,
            status="completed" if completed else "failed",
            termination_reason=reason.value,
            error_code=error_code,
            error_message=None if completed else final["message"][:300],
            answer=state.get("answer") if completed else None,
            citations=state.get("citations", []) if completed else [],
            route_path=state.get("route_path", []),
            evidence=state.get("evidence", []),
            usage=usage.model_dump(),
            estimated_cost_usd=estimate_cost_usd(usage.tokens_in, usage.tokens_out, self.cost_per_1k_usd),
            finished_at=datetime.now(UTC),
        )
        runs_finished.labels(reason.value).inc()
        run_seconds.observe(time.monotonic() - started)
        logger.info("run_finished policy=%s reason=%s", POLICY_VERSION, reason.value)

    async def _persist_progress(self, run_id: str, state: SupervisorState) -> None:
        usage = BudgetUsage(**state["usage"]).model_copy(
            update={"elapsed_ms": int((time.monotonic() - state["started"]) * 1000)}
        )
        await self.store.update_run(
            run_id, usage=usage.model_dump(), evidence=state.get("evidence", []), route_path=state.get("route_path", [])
        )
