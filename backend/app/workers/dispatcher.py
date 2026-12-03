"""Dispatcher: the only side-effecting worker. Writes to a fixture outbox keyed by Idempotency-Key."""

from .base import WorkerContext, WorkerOutput, WorkerSpec


async def run(context: WorkerContext) -> WorkerOutput:
    if context.ledger is None or not context.idempotency_key:
        raise RuntimeError("dispatcher requires a ledger and an idempotency key; the gate should have denied this")
    written = [item for item in context.evidence if item["worker"] == "writer" and item["status"] == "ok"]
    payload = {"message": written[-1]["output"][:300] if written else "", "recipient": "manager (fixture outbox)"}
    stored, created = await context.ledger.record_side_effect(
        context.tenant_id, context.idempotency_key, "dispatcher", payload
    )
    if created:
        return WorkerOutput(status="ok", output="Dispatched the answer to the fixture outbox.")
    return WorkerOutput(
        status="ok", output="Already dispatched for this Idempotency-Key; the stored result was reused."
    )


SPEC = WorkerSpec(
    name="dispatcher",
    description="Side effect: sends the drafted answer to a fixture outbox. Needs an Idempotency-Key.",
    required_role="operator",
    side_effect=True,
    requires_idempotency_key=True,
    requires_evidence=True,
    run=run,
)
