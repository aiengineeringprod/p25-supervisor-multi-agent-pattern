"""Graph nodes: supervisor (propose), authorize (gate), worker (bounded attempts) and finish (terminal record).

Every node checks cancellation and the deadline first. The supervisor node checks the step and token budgets
before it calls the router, and the authorize node checks the handoff budget before any worker runs.
"""

import asyncio
import hashlib
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from opentelemetry import trace
from pydantic import ValidationError

from ..budget import can_afford, remaining_seconds
from ..contracts import BudgetLimits, BudgetUsage, Proposal
from ..errors import DependencyError, WorkerError
from ..providers.base import RouteRequest
from ..telemetry import handoffs_total, injection_flags, loop_detections, policy_denials, tokens_used
from ..workers.base import WorkerContext, WorkerSpec
from .deps import SupervisorDeps
from .gates import RESERVE_TOKENS, Decision, evaluate_finish, evaluate_route, signature
from .state import SupervisorState, terminal

OUTPUT_LIMIT = 1000
FAULT_DELAY_SECONDS = 5.0
Node = Callable[[SupervisorState], Awaitable[dict[str, Any]]]


class _Emitter:
    """Appends ordered events. Sequence numbers are per run and never reused."""

    def __init__(self, deps: SupervisorDeps, state: SupervisorState):
        self.sink = deps.sink
        self.run_id = state["run_id"]
        self.started = state["started"]
        self.seq = state.get("seq", 0)

    async def emit(
        self,
        *,
        kind: str,
        actor: str,
        subject: str,
        outcome: str,
        summary: str,
        detail: dict[str, Any] | None = None,
        since: float | None = None,
    ) -> None:
        now = time.monotonic()
        self.seq += 1
        await self.sink.add_event(
            self.run_id,
            {
                "seq": self.seq,
                "span_id": uuid4().hex[:16],
                "kind": kind,
                "actor": actor,
                "subject": subject[:120],
                "outcome": outcome,
                "summary": summary[:240],
                "detail": detail or {},
                "offset_ms": max(0, int((now - self.started) * 1000)),
                "duration_ms": max(0, int((now - since) * 1000)) if since else 0,
                "created_at": datetime.now(UTC),
            },
        )


async def _checkpoint(state: SupervisorState, em: _Emitter) -> dict[str, Any] | None:
    """Cancellation and the hard deadline apply at every node boundary."""
    if await em.sink.is_cancel_requested(state["run_id"]):
        await em.emit(
            kind="guard",
            actor="runtime",
            subject="RUN_CANCELLED",
            outcome="denied",
            summary="Cancellation was requested. The run stops at this checkpoint.",
        )
        return terminal("cancelled", "RUN_CANCELLED", "Cancelled by an operator")
    if time.monotonic() >= state["deadline"]:
        await em.emit(
            kind="guard",
            actor="runtime",
            subject="DEADLINE_EXCEEDED",
            outcome="denied",
            summary="The run reached its deadline before the next step.",
        )
        return terminal("timed_out", "DEADLINE_EXCEEDED", "The run exceeded its deadline")
    return None


def _latest_ok(evidence: list[dict[str, Any]], worker: str) -> dict[str, Any] | None:
    matches = [item for item in evidence if item["worker"] == worker and item["status"] == "ok"]
    return matches[-1] if matches else None


def make_supervisor_node(deps: SupervisorDeps) -> Node:
    async def supervisor(state: SupervisorState) -> dict[str, Any]:
        em = _Emitter(deps, state)
        usage = BudgetUsage(**state["usage"])
        limits = BudgetLimits(**state["limits"])
        stop = await _checkpoint(state, em)
        if stop is None and usage.steps >= limits.step_budget:
            stop = terminal("budget_exhausted", "STEP_BUDGET_EXHAUSTED", "The supervisor used its step budget")
            await em.emit(
                kind="guard",
                actor="supervisor",
                subject="STEP_BUDGET_EXHAUSTED",
                outcome="denied",
                summary=f"Step budget of {limits.step_budget} is spent. No further decision.",
            )
        if stop is None and not can_afford(usage.tokens_in + usage.tokens_out, RESERVE_TOKENS, limits.token_budget):
            stop = terminal("budget_exhausted", "TOKEN_BUDGET_EXHAUSTED", "The supervisor used its token budget")
            await em.emit(
                kind="guard",
                actor="supervisor",
                subject="TOKEN_BUDGET_EXHAUSTED",
                outcome="denied",
                summary="The next model call would exceed the token budget.",
            )
        if stop is not None:
            return {"terminal": stop, "next": "finish", "usage": usage.model_dump(), "seq": em.seq}

        usage.steps += 1
        request = RouteRequest(
            task=state["task"],
            purpose=state["purpose"],
            step_index=usage.steps,
            workers=sorted(deps.registry),
            evidence=[
                {"worker": item["worker"], "status": item["status"], "citations": item["citations"]}
                for item in state["evidence"]
            ],
            last_worker=state.get("last_worker"),
            last_status=state.get("last_status"),
        )
        started = time.monotonic()
        try:
            result = await deps.router.propose(state["scenario"], request)
        except DependencyError as exc:
            await em.emit(
                kind="route",
                actor="supervisor",
                subject=exc.code,
                outcome="error",
                summary=f"The router failed: {exc.code}",
                since=started,
            )
            return {
                "terminal": terminal("dependency_failed", exc.code, exc.message),
                "next": "finish",
                "usage": usage.model_dump(),
                "seq": em.seq,
            }
        usage.tokens_in += result.tokens_in
        usage.tokens_out += result.tokens_out
        tokens_used.labels("in").inc(result.tokens_in)
        tokens_used.labels("out").inc(result.tokens_out)

        try:
            proposal = Proposal.model_validate(result.proposal)
            if proposal.action == "route" and not proposal.worker:
                raise ValueError("route needs a worker")
        except (ValidationError, ValueError):
            usage.invalid_proposals += 1
            await em.emit(
                kind="route",
                actor="supervisor",
                subject="PROPOSAL_INVALID",
                outcome="denied",
                summary="The proposal did not match the schema. It was rejected before any gate.",
                since=started,
            )
            return {
                "terminal": terminal("validation_failed", "PROPOSAL_INVALID", "The supervisor proposal was not valid"),
                "next": "finish",
                "usage": usage.model_dump(),
                "seq": em.seq,
            }

        if proposal.action == "finish":
            denial = evaluate_finish(state["evidence"])
            if denial is not None:
                return await _deny(em, state, usage, denial, actor="finish gate")
            writer = _latest_ok(state["evidence"], "writer")
            await em.emit(
                kind="route",
                actor="supervisor",
                subject="finish",
                outcome="recorded",
                summary=f"Finish: {proposal.reason or 'answer drafted'}",
                since=started,
            )
            return {
                "terminal": terminal("completed", None, "Completed with a cited answer"),
                "answer": writer["output"] if writer else None,
                "citations": writer["citations"] if writer else [],
                "next": "finish",
                "usage": usage.model_dump(),
                "seq": em.seq,
            }

        await em.emit(
            kind="route",
            actor="supervisor",
            subject=proposal.worker or "",
            outcome="proposed",
            summary=f"Route to {proposal.worker}: {proposal.reason or 'no reason given'}",
            detail={
                "worker": proposal.worker,
                "reason": proposal.reason,
                "instruction_sha256": hashlib.sha256((proposal.input or "").encode()).hexdigest()[:16],
            },
            since=started,
        )
        pending = {"worker": proposal.worker, "input": proposal.input or state["task"], "reason": proposal.reason}
        return {"pending": pending, "next": "authorize", "usage": usage.model_dump(), "seq": em.seq}

    return supervisor


async def _deny(
    em: _Emitter, state: SupervisorState, usage: BudgetUsage, decision: Decision, *, actor: str
) -> dict[str, Any]:
    usage.policy_denials += 1
    policy_denials.labels(decision.code).inc()
    if decision.code == "LOOP_DETECTED":
        loop_detections.inc()
    kind = "guard" if decision.reason in {"loop_detected", "budget_exhausted"} else "policy"
    await em.emit(kind=kind, actor=actor, subject=decision.code, outcome="denied", summary=decision.message)
    return {
        "terminal": terminal(decision.reason, decision.code, decision.message),
        "next": "finish",
        "pending": None,
        "usage": usage.model_dump(),
        "seq": em.seq,
    }


def make_authorize_node(deps: SupervisorDeps) -> Node:
    async def authorize(state: SupervisorState) -> dict[str, Any]:
        em = _Emitter(deps, state)
        usage = BudgetUsage(**state["usage"])
        limits = BudgetLimits(**state["limits"])
        pending = state.get("pending") or {}
        worker = pending.get("worker") or ""
        instruction = pending.get("input") or state["task"]
        decision = evaluate_route(
            worker=worker,
            registry=deps.registry,
            principal_role=state["role"],
            idempotency_key=state.get("idempotency_key"),
            evidence=state["evidence"],
            history=state["history"],
            instruction=instruction,
        )
        if decision is None and usage.handoffs >= limits.handoff_budget:
            decision = Decision(
                "HANDOFF_BUDGET_EXHAUSTED",
                "budget_exhausted",
                f"The run used its handoff budget of {limits.handoff_budget}.",
            )
        if decision is not None:
            return await _deny(em, state, usage, decision, actor="policy")
        usage.handoffs += 1
        await em.emit(
            kind="policy",
            actor="policy",
            subject=worker,
            outcome="allowed",
            summary=f"Policy allowed {worker} (handoff {usage.handoffs} of {limits.handoff_budget})",
        )
        await em.emit(
            kind="handoff",
            actor="supervisor",
            subject=worker,
            outcome="allowed",
            summary=f"Handoff to {worker}",
            detail={"handoff": usage.handoffs},
        )
        return {
            "usage": usage.model_dump(),
            "history": state["history"] + [signature(worker, instruction)],
            "next": "worker",
            "seq": em.seq,
        }

    return authorize


async def _invoke(spec: WorkerSpec, context: WorkerContext, faults: list[dict[str, Any]], counts: dict[str, int]):
    """Runs one attempt. Faults come from the versioned scenario and apply only when fault injection is enabled."""
    for fault in faults:
        if fault.get("worker") != spec.name:
            continue
        key = f"{spec.name}:{fault['kind']}"
        if counts.get(key, 0) >= int(fault.get("times", 1)):
            continue
        counts[key] = counts.get(key, 0) + 1
        kind = fault["kind"]
        if kind == "transient":
            raise WorkerError("DEPENDENCY_UNAVAILABLE", "Transient worker error (fault injection)", transient=True)
        if kind == "slow":
            await asyncio.sleep(float(fault.get("delay_seconds", FAULT_DELAY_SECONDS)))
            raise WorkerError("DEPENDENCY_TIMEOUT", "Worker was too slow (fault injection)", transient=True)
        if kind == "lost_response":
            await spec.run(context)  # the side effect commits; the response is then lost
            raise WorkerError(
                "UNKNOWN_REMOTE_OUTCOME",
                "Response lost after the side effect (fault injection)",
                transient=True,
                reason="unknown_outcome",
            )
    return await spec.run(context)


def make_worker_node(deps: SupervisorDeps) -> Node:
    async def worker(state: SupervisorState) -> dict[str, Any]:
        em = _Emitter(deps, state)
        usage = BudgetUsage(**state["usage"])
        limits = BudgetLimits(**state["limits"])
        stop = await _checkpoint(state, em)
        if stop is not None:
            return {"terminal": stop, "next": "finish", "usage": usage.model_dump(), "seq": em.seq, "pending": None}

        pending = state.get("pending") or {}
        name = pending["worker"]
        spec = deps.registry[name]
        faults = list(state["scenario"].get("faults", [])) if deps.fault_injection else []
        counts = dict(state.get("fault_counts", {}))
        context = WorkerContext(
            task=state["task"],
            instruction=pending["input"],
            evidence=[
                {"worker": e["worker"], "status": e["status"], "output": e["output"], "citations": e["citations"]}
                for e in state["evidence"]
            ],
            scenario=state["scenario"],
            tenant_id=state["tenant_id"],
            idempotency_key=state.get("idempotency_key"),
            ledger=deps.sink,
        )
        failure: WorkerError | None = None
        output = None
        for attempt in range(1, limits.max_retries + 2):
            remaining = remaining_seconds(state["deadline"], time.monotonic())
            if remaining <= 0:
                failure = WorkerError(
                    "DEADLINE_EXCEEDED", "No time left for another attempt", transient=False, reason="timed_out"
                )
                break
            started = time.monotonic()
            try:
                output = await asyncio.wait_for(
                    _invoke(spec, context, faults, counts), timeout=min(deps.attempt_timeout_seconds, remaining)
                )
            except TimeoutError:
                failure = WorkerError("DEPENDENCY_TIMEOUT", "Worker attempt timed out", transient=True)
                outcome = "timeout"
            except WorkerError as exc:
                failure = exc
                outcome = "unknown" if exc.reason == "unknown_outcome" else "error"
            else:
                break
            if not failure.transient:
                await em.emit(
                    kind="worker",
                    actor=name,
                    subject=name,
                    outcome="error",
                    summary=failure.message,
                    detail={"attempt": attempt, "code": failure.code},
                    since=started,
                )
                break
            if attempt <= limits.max_retries:
                usage.retries += 1
                await em.emit(
                    kind="worker",
                    actor=name,
                    subject=name,
                    outcome="retried",
                    summary=f"{failure.code}: retrying ({attempt} of {limits.max_retries})",
                    detail={"attempt": attempt, "code": failure.code},
                    since=started,
                )
                backoff = deps.backoff_base_seconds * (2 ** (attempt - 1))
                await asyncio.sleep(min(backoff, remaining_seconds(state["deadline"], time.monotonic())))
                failure = None
            else:
                await em.emit(
                    kind="worker",
                    actor=name,
                    subject=name,
                    outcome=outcome,
                    summary=f"{failure.code}: no retries left",
                    detail={"attempt": attempt, "code": failure.code},
                    since=started,
                )

        if output is None:
            if failure is not None and not failure.transient:
                reason = failure.reason
            elif failure is not None and failure.reason == "timed_out":
                reason = "timed_out"
            else:
                reason = "unknown_outcome" if spec.side_effect else "dependency_failed"
            code = failure.code if failure else "DEPENDENCY_UNAVAILABLE"
            handoffs_total.labels(name, reason).inc()
            return {
                "terminal": terminal(reason, code, failure.message if failure else "Worker failed"),
                "next": "finish",
                "usage": usage.model_dump(),
                "seq": em.seq,
                "pending": None,
                "fault_counts": counts,
            }

        text = output.output[:OUTPUT_LIMIT]
        usage.injection_flags += output.flagged
        if output.flagged:
            injection_flags.inc(output.flagged)
        handoffs_total.labels(name, output.status).inc()
        await em.emit(
            kind="worker",
            actor=name,
            subject=name,
            outcome="ok",
            summary=f"{name} returned {output.status}",
            detail={"status": output.status, "citations": output.citations[:10], "flagged": output.flagged},
        )
        item = {
            "worker": name,
            "status": output.status,
            "output": text,
            "citations": output.citations[:10],
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "trust": "untrusted",
        }
        return {
            "evidence": state["evidence"] + [item],
            "route_path": state["route_path"] + [name],
            "last_worker": name,
            "last_status": output.status,
            "pending": None,
            "next": "supervisor",
            "usage": usage.model_dump(),
            "fault_counts": counts,
            "seq": em.seq,
        }

    return worker


def make_finish_node(deps: SupervisorDeps) -> Node:
    async def finish(state: SupervisorState) -> dict[str, Any]:
        em = _Emitter(deps, state)
        final = state.get("terminal") or terminal(
            "internal_failure", "INTERNAL_FAILURE", "The supervisor ended without a terminal decision"
        )
        await em.emit(
            kind="finish",
            actor="runtime",
            subject=final["reason"],
            outcome="ok" if final["reason"] == "completed" else "error",
            summary=f"Run ended: {final['reason']}",
            detail={"error_code": final.get("error_code")},
        )
        return {"terminal": final, "seq": em.seq}

    return finish


def traced(name: str, node: Node) -> Node:
    async def wrapper(state: SupervisorState) -> dict[str, Any]:
        with trace.get_tracer("p25-supervisor-multi-agent").start_as_current_span(f"p25.{name}") as span:
            span.set_attribute("p25.run_id_hash", hashlib.sha256(state["run_id"].encode()).hexdigest()[:12])
            return await node(state)

    return wrapper
