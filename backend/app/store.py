"""Durable state: runs, routing/worker events and side-effect records. Every run query is tenant-scoped."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

JSON_COLUMNS = ("limits", "usage", "evidence", "citations", "route_path", "detail", "result")


def _decode(row: Any) -> dict[str, Any]:
    data = dict(row._mapping)
    for key in JSON_COLUMNS:
        if isinstance(data.get(key), str):
            data[key] = json.loads(data[key])
    for key in ("id", "run_id"):
        if isinstance(data.get(key), UUID):
            data[key] = str(data[key])
    return data


class RunStore:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def insert_run(self, row: dict[str, Any]) -> None:
        values = dict(row)
        values["limits"] = json.dumps(values["limits"])
        values["usage"] = json.dumps(values.get("usage", {}))
        values["evidence"] = json.dumps(values.get("evidence", []))
        values["citations"] = json.dumps(values.get("citations", []))
        values["route_path"] = json.dumps(values.get("route_path", []))
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO runs_v1 (id, tenant_id, caller_id, role, purpose, scenario, task_hash,
                      task_preview, status, limits, usage, evidence, citations, route_path, idempotency_key,
                      fingerprint, correlation_id, trace_id, created_at, updated_at)
                    VALUES (:id, :tenant_id, :caller_id, :role, :purpose, :scenario, :task_hash,
                      :task_preview, :status, CAST(:limits AS jsonb), CAST(:usage AS jsonb),
                      CAST(:evidence AS jsonb), CAST(:citations AS jsonb), CAST(:route_path AS jsonb),
                      :idempotency_key, :fingerprint, :correlation_id, :trace_id, :created_at, :updated_at)
                    """
                ),
                values,
            )

    async def find_by_idempotency(self, tenant_id: str, key: str) -> dict[str, Any] | None:
        async with self.engine.connect() as connection:
            row = (
                await connection.execute(
                    text("SELECT * FROM runs_v1 WHERE tenant_id = :tenant AND idempotency_key = :key"),
                    {"tenant": tenant_id, "key": key},
                )
            ).first()
        return _decode(row) if row else None

    async def get_run(self, tenant_id: str, run_id: str) -> dict[str, Any] | None:
        async with self.engine.connect() as connection:
            row = (
                await connection.execute(
                    text("SELECT * FROM runs_v1 WHERE tenant_id = :tenant AND id = CAST(:id AS uuid)"),
                    {"tenant": tenant_id, "id": run_id},
                )
            ).first()
        return _decode(row) if row else None

    async def list_runs(self, tenant_id: str, limit: int) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            rows = (
                await connection.execute(
                    text("SELECT * FROM runs_v1 WHERE tenant_id = :tenant ORDER BY created_at DESC LIMIT :limit"),
                    {"tenant": tenant_id, "limit": limit},
                )
            ).all()
        return [_decode(row) for row in rows]

    async def update_run(self, run_id: str, **fields: Any) -> None:
        encoded = dict(fields)
        assignments = []
        for key in list(encoded):
            if key in JSON_COLUMNS:
                encoded[key] = json.dumps(encoded[key])
                assignments.append(f"{key} = CAST(:{key} AS jsonb)")
            else:
                assignments.append(f"{key} = :{key}")
        encoded["updated_at"] = datetime.now(UTC)
        assignments.append("updated_at = :updated_at")
        encoded["run_id"] = run_id
        async with self.engine.begin() as connection:
            await connection.execute(
                text(f"UPDATE runs_v1 SET {', '.join(assignments)} WHERE id = CAST(:run_id AS uuid)"),
                encoded,
            )

    async def request_cancel(self, tenant_id: str, run_id: str) -> dict[str, Any] | None:
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE runs_v1 SET cancel_requested = true, updated_at = :now "
                    "WHERE tenant_id = :tenant AND id = CAST(:id AS uuid)"
                ),
                {"tenant": tenant_id, "id": run_id, "now": datetime.now(UTC)},
            )
        return await self.get_run(tenant_id, run_id)

    async def is_cancel_requested(self, run_id: str) -> bool:
        async with self.engine.connect() as connection:
            value = await connection.scalar(
                text("SELECT cancel_requested FROM runs_v1 WHERE id = CAST(:id AS uuid)"), {"id": run_id}
            )
        return bool(value)

    async def add_event(self, run_id: str, event: dict[str, Any]) -> None:
        values = {**event, "run_id": run_id, "detail": json.dumps(event.get("detail", {}))}
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO run_events_v1 (run_id, seq, span_id, kind, actor, subject, outcome, summary,
                      detail, offset_ms, duration_ms, created_at)
                    VALUES (CAST(:run_id AS uuid), :seq, :span_id, :kind, :actor, :subject, :outcome, :summary,
                      CAST(:detail AS jsonb), :offset_ms, :duration_ms, :created_at)
                    """
                ),
                values,
            )

    async def list_events(self, run_id: str) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            rows = (
                await connection.execute(
                    text(
                        "SELECT seq, span_id, kind, actor, subject, outcome, summary, detail, offset_ms, "
                        "duration_ms, created_at FROM run_events_v1 WHERE run_id = CAST(:id AS uuid) ORDER BY seq"
                    ),
                    {"id": run_id},
                )
            ).all()
        return [_decode(row) for row in rows]

    async def record_side_effect(
        self, tenant_id: str, key: str, worker: str, result: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        """Insert-or-return. Returns (stored_result, created). A repeated key returns the first result."""
        async with self.engine.begin() as connection:
            inserted = await connection.scalar(
                text(
                    "INSERT INTO side_effects_v1 (tenant_id, idempotency_key, worker, result, created_at) "
                    "VALUES (:tenant, :key, :worker, CAST(:result AS jsonb), :now) "
                    "ON CONFLICT DO NOTHING RETURNING 1"
                ),
                {
                    "tenant": tenant_id,
                    "key": key,
                    "worker": worker,
                    "result": json.dumps(result),
                    "now": datetime.now(UTC),
                },
            )
            if inserted:
                return result, True
            stored = await connection.scalar(
                text(
                    "SELECT result FROM side_effects_v1 WHERE tenant_id = :tenant AND idempotency_key = :key "
                    "AND worker = :worker"
                ),
                {"tenant": tenant_id, "key": key, "worker": worker},
            )
        if isinstance(stored, str):
            stored = json.loads(stored)
        return stored, False

    async def reconcile_interrupted(self) -> int:
        """Runs that were queued or running when the process stopped cannot be resumed safely."""
        async with self.engine.begin() as connection:
            result = await connection.execute(
                text(
                    "UPDATE runs_v1 SET status = 'failed', termination_reason = 'internal_failure', "
                    "error_code = 'RUN_INTERRUPTED', error_message = 'Run was interrupted by a restart', "
                    "finished_at = :now, updated_at = :now WHERE status IN ('queued','running')"
                ),
                {"now": datetime.now(UTC)},
            )
        return result.rowcount or 0

    async def runs_since(self, tenant_id: str, hours: int) -> list[dict[str, Any]]:
        since = datetime.now(UTC) - timedelta(hours=hours)
        async with self.engine.connect() as connection:
            rows = (
                await connection.execute(
                    text("SELECT * FROM runs_v1 WHERE tenant_id = :tenant AND created_at >= :since"),
                    {"tenant": tenant_id, "since": since},
                )
            ).all()
        return [_decode(row) for row in rows]

    async def event_counts_since(self, tenant_id: str, hours: int) -> dict[str, int]:
        """Counts of policy denials and loop detections for one tenant over a window."""
        since = datetime.now(UTC) - timedelta(hours=hours)
        async with self.engine.connect() as connection:
            rows = (
                await connection.execute(
                    text(
                        "SELECT e.kind, e.outcome, e.subject, count(*) AS n FROM run_events_v1 e "
                        "JOIN runs_v1 r ON r.id = e.run_id WHERE r.tenant_id = :tenant AND e.created_at >= :since "
                        "GROUP BY e.kind, e.outcome, e.subject"
                    ),
                    {"tenant": tenant_id, "since": since},
                )
            ).all()
        counts = {"policy_denials": 0, "loop_detections": 0}
        for row in rows:
            if row.kind == "policy" and row.outcome == "denied":
                counts["policy_denials"] += int(row.n)
            if row.subject == "LOOP_DETECTED":
                counts["loop_detections"] += int(row.n)
        return counts
