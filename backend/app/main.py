"""FastAPI application. Every route except health requires X-API-Key; tenant and caller come from the credential."""

import hashlib
import hmac
import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .config import Settings
from .contracts import (
    API_VERSION,
    POLICY_VERSION,
    BudgetLimits,
    BudgetUsage,
    CancelResponse,
    ErrorResponse,
    EventView,
    EvidenceView,
    OpsSummary,
    Principal,
    Role,
    RunCreate,
    RunView,
    ScenarioView,
    SessionView,
    WorkerView,
    role_at_least,
)
from .db import create_engine_for, database_ready, initialize_schema
from .errors import DomainError
from .fixtures import load_json
from .providers import build_router
from .store import RunStore
from .supervisor.deps import SupervisorDeps
from .supervisor.runner import SupervisorRunner
from .telemetry import configure_tracing
from .workers import WORKERS

logger = logging.getLogger("p25")
APP_ROOT = Path(__file__).resolve().parent
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
RunId = Annotated[str, PathParam(min_length=36, max_length=36, pattern=r"^[0-9a-f-]{36}$")]

# Allowlisted source for the Code Explained tab. Configuration and secrets are deliberately absent.
CODE_MODULES: dict[str, str] = {
    "graph": "supervisor/graph.py",
    "nodes": "supervisor/nodes.py",
    "gates": "supervisor/gates.py",
    "routing": "supervisor/routing_policy.py",
    "runner": "supervisor/runner.py",
    "researcher": "workers/researcher.py",
    "analyst": "workers/analyst.py",
    "writer": "workers/writer.py",
    "dispatcher": "workers/dispatcher.py",
    "untrusted": "untrusted.py",
    "budget": "budget.py",
    "store": "store.py",
    "api": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$")
]


def require(principal: Principal, role: str) -> None:
    if not role_at_least(principal.role, role):
        raise DomainError(403, "ROLE_REQUIRED", f"This action needs role {role}")


def same_identity(tenant_id: str, caller_id: str, principal: Principal) -> None:
    if tenant_id != principal.tenant_id or caller_id != principal.caller_id:
        raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the API key")


def redact(text: str) -> str:
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)


def percentile(values: list[float], pct: int) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(pct / 100 * len(ordered) + 0.5) - 1))
    return round(ordered[index], 1)


def to_run_view(row: dict[str, Any], settings: Settings) -> RunView:
    return RunView(
        id=row["id"],
        tenant_id=row["tenant_id"],
        caller_id=row["caller_id"],
        purpose=row["purpose"],
        scenario=row["scenario"],
        task_preview=row["task_preview"],
        status=row["status"],
        termination_reason=row["termination_reason"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        answer=row["answer"],
        citations=row["citations"] or [],
        route_path=row["route_path"] or [],
        evidence=[EvidenceView(**item) for item in row["evidence"] or []],
        limits=BudgetLimits(**row["limits"]),
        usage=BudgetUsage(**(row["usage"] or {})),
        estimated_cost_usd=row["estimated_cost_usd"],
        idempotency_key=row["idempotency_key"],
        correlation_id=row["correlation_id"],
        trace_id=row["trace_id"],
        cancel_requested=row["cancel_requested"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        policy_version=POLICY_VERSION,
    )


def create_app(settings: Settings | None = None, router: Any | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        store = RunStore(engine)
        deps = SupervisorDeps(
            sink=store,
            router=router or build_router(configured),
            registry=WORKERS,
            attempt_timeout_seconds=configured.attempt_timeout_seconds,
            backoff_base_seconds=configured.backoff_base_seconds,
            fault_injection=configured.fault_injection,
        )
        app.state.settings = configured
        app.state.engine = engine
        app.state.store = store
        app.state.runner = SupervisorRunner(
            deps, store, configured.max_concurrent_runs, configured.cost_per_1k_tokens_usd
        )
        tracing = configure_tracing()
        try:
            await initialize_schema(engine)
            interrupted = await store.reconcile_interrupted()
            if interrupted:
                logger.warning("reconciled_interrupted_runs count=%s", interrupted)
            yield
        finally:
            await app.state.runner.cancel_all()
            await engine.dispose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P25 | Supervisor Multi-Agent Pattern",
        version="1.0.0",
        description=(
            "A supervisor routes one task to specialist workers (researcher, analyst, writer, dispatcher) under "
            "deny-by-default gates. Every handoff is bounded by a step budget, a handoff budget, a token budget, "
            "a deadline and a loop guard. Every request requires X-API-Key; tenant and caller come from the "
            "credential, never from model output. Each run returns its route path, worker outputs and an ordered "
            "event trace. Side-effecting workers require an Idempotency-Key."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 503)},
        swagger_ui_parameters={"persistAuthorization": False},
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": "1.0.0", "api_version": API_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            if not await database_ready(request.app.state.engine):
                raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready")
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get(
        "/api/v1/session",
        tags=["Session"],
        summary="Authenticated identity and runtime mode",
        response_model=SessionView,
    )
    async def session(request: Request, principal: Identity) -> SessionView:
        return SessionView(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            role=principal.role,
            provider=request.app.state.settings.provider,
            fault_injection=request.app.state.settings.fault_injection,
            policy_version=POLICY_VERSION,
        )

    @app.get("/metrics", tags=["Operations"], summary="Steward-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != Role.STEWARD:
            raise DomainError(403, "STEWARD_REQUIRED", "Metrics require a steward identity")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.get("/api/v1/code/{module}", tags=["Learning"], summary="Allowlisted source for Code Explained")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "Module is not on the learning allowlist")
        return {
            "module": module,
            "path": f"backend/app/{relative}",
            "source": (APP_ROOT / relative).read_text(encoding="utf-8"),
        }

    @app.get(
        "/api/v1/workers",
        tags=["Capabilities"],
        summary="Registered workers and their least-privilege roles",
        response_model=list[WorkerView],
    )
    async def workers(principal: Identity) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "required_role": spec.required_role,
                "side_effect": spec.side_effect,
                "requires_idempotency_key": spec.requires_idempotency_key,
                "requires_evidence": spec.requires_evidence,
            }
            for spec in WORKERS.values()
        ]

    @app.get(
        "/api/v1/scenarios",
        tags=["Capabilities"],
        summary="Versioned scenarios and the termination reason each should produce",
        response_model=list[ScenarioView],
    )
    async def scenarios(principal: Identity) -> list[dict[str, Any]]:
        catalogue = load_json("scenarios.json")
        return [
            {
                "name": name,
                "version": catalogue["version"],
                "description": item["description"],
                "sample_task": item["sample_task"],
                "expected_reason": item["expected_reason"],
                "scripted_router": "router_script" in item,
            }
            for name, item in catalogue["scenarios"].items()
        ]

    @app.post(
        "/api/v1/runs",
        tags=["Runs"],
        summary="Start one supervised run",
        description=(
            "Creates a run and executes it in the background. Returns 202 with status queued. A repeated "
            "Idempotency-Key with the same body returns 200 and the existing run. A repeated key with a different "
            "body returns 409. Routing to the dispatcher requires an Idempotency-Key."
        ),
        status_code=202,
        response_model=RunView,
        responses={
            200: {"model": RunView, "description": "Idempotent replay of an existing run"},
            409: {"model": ErrorResponse},
        },
    )
    async def create_run(
        request: Request,
        response: Response,
        body: RunCreate,
        principal: Identity,
        idempotency_key: IdempotencyKey = None,
    ) -> RunView:
        require(principal, "operator")
        same_identity(body.tenant_id, body.caller_id, principal)
        app_state = request.app.state
        catalogue = load_json("scenarios.json")["scenarios"]
        if body.scenario not in catalogue:
            raise DomainError(404, "SCENARIO_NOT_FOUND", "No scenario with that name")
        fingerprint = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True).encode()).hexdigest()
        store: RunStore = app_state.store
        if idempotency_key:
            existing = await store.find_by_idempotency(principal.tenant_id, idempotency_key)
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This key was used with a different request")
                response.status_code = 200
                return to_run_view(existing, app_state.settings)
        runner: SupervisorRunner = app_state.runner
        if runner.active >= runner.max_concurrent:
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many runs are active. Retry after a run finishes.")
        now = datetime.now(UTC)
        run_id = str(uuid4())
        limits = BudgetLimits(
            step_budget=body.step_budget,
            handoff_budget=body.handoff_budget,
            token_budget=body.token_budget,
            deadline_seconds=body.deadline_seconds,
            max_retries=body.max_retries,
        )
        row = {
            "id": run_id,
            "tenant_id": principal.tenant_id,
            "caller_id": principal.caller_id,
            "role": principal.role.value,
            "purpose": body.purpose,
            "scenario": body.scenario,
            "task_hash": hashlib.sha256(body.task.encode()).hexdigest(),
            "task_preview": redact(body.task)[:120],
            "status": "queued",
            "limits": limits.model_dump(),
            "usage": BudgetUsage().model_dump(),
            "evidence": [],
            "citations": [],
            "route_path": [],
            "idempotency_key": idempotency_key,
            "fingerprint": fingerprint,
            "correlation_id": body.correlation_id or request.state.request_id,
            "trace_id": uuid4().hex,
            "created_at": now,
            "updated_at": now,
        }
        try:
            await store.insert_run(row)
        except IntegrityError as exc:
            existing = await store.find_by_idempotency(principal.tenant_id, idempotency_key or "")
            if existing and existing["fingerprint"] == fingerprint:
                response.status_code = 200
                return to_run_view(existing, app_state.settings)
            raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This key was used with a different request") from exc
        try:
            runner.submit(row, body.task, catalogue[body.scenario])
        except DomainError:
            await store.update_run(
                run_id,
                status="failed",
                termination_reason="internal_failure",
                error_code="CAPACITY_EXHAUSTED",
                finished_at=datetime.now(UTC),
            )
            raise DomainError(
                429, "CAPACITY_EXHAUSTED", "Too many runs are active. Retry after a run finishes."
            ) from None
        created = await store.get_run(principal.tenant_id, run_id)
        return to_run_view(created or row, app_state.settings)

    @app.get("/api/v1/runs", tags=["Runs"], summary="List this tenant's recent runs", response_model=list[RunView])
    async def list_runs(request: Request, principal: Identity, limit: int = 20) -> list[RunView]:
        rows = await request.app.state.store.list_runs(principal.tenant_id, min(max(limit, 1), 100))
        return [to_run_view(row, request.app.state.settings) for row in rows]

    async def tenant_run(request: Request, principal: Principal, run_id: str) -> dict[str, Any]:
        row = await request.app.state.store.get_run(principal.tenant_id, run_id)
        if row is None:  # another tenant's run is indistinguishable from a missing one
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that id in this tenant")
        return row

    @app.get(
        "/api/v1/runs/{run_id}",
        tags=["Runs"],
        summary="Get one run: status, reason, route path and outputs",
        response_model=RunView,
    )
    async def get_run(request: Request, run_id: RunId, principal: Identity) -> RunView:
        row = await tenant_run(request, principal, run_id)
        return to_run_view(row, request.app.state.settings)

    @app.get(
        "/api/v1/runs/{run_id}/events",
        tags=["Runs"],
        summary="Ordered routing decisions, policy gates, handoffs, worker attempts and guards",
        response_model=list[EventView],
    )
    async def get_events(request: Request, run_id: RunId, principal: Identity) -> list[dict[str, Any]]:
        await tenant_run(request, principal, run_id)
        return await request.app.state.store.list_events(run_id)

    @app.post(
        "/api/v1/runs/{run_id}/cancel",
        tags=["Runs"],
        status_code=202,
        summary="Request cancellation at the next checkpoint",
        response_model=CancelResponse,
    )
    async def cancel_run(request: Request, run_id: RunId, principal: Identity) -> CancelResponse:
        require(principal, "operator")
        row = await tenant_run(request, principal, run_id)
        if row["status"] in {"completed", "failed"}:
            raise DomainError(409, "RUN_TERMINAL", "The run has already finished")
        updated = await request.app.state.store.request_cancel(principal.tenant_id, run_id)
        return CancelResponse(run_id=run_id, cancel_requested=True, status=(updated or row)["status"])

    @app.get(
        "/api/v1/ops/summary",
        tags=["Operations"],
        summary="Tenant operational summary over 24 hours",
        response_model=OpsSummary,
    )
    async def ops_summary(request: Request, principal: Identity) -> OpsSummary:
        store: RunStore = request.app.state.store
        rows = await store.runs_since(principal.tenant_id, hours=24)
        reasons: dict[str, int] = {}
        durations: list[float] = []
        totals = {"handoffs": 0, "retries": 0, "injection_flags": 0, "tokens": 0}
        cost = 0.0
        for row in rows:
            usage = BudgetUsage(**(row["usage"] or {}))
            totals["handoffs"] += usage.handoffs
            totals["retries"] += usage.retries
            totals["injection_flags"] += usage.injection_flags
            totals["tokens"] += usage.tokens_in + usage.tokens_out
            cost += row.get("estimated_cost_usd") or 0.0
            reason = row["termination_reason"]
            if reason:
                reasons[reason] = reasons.get(reason, 0) + 1
                if row["started_at"] and row["finished_at"]:
                    durations.append((row["finished_at"] - row["started_at"]).total_seconds() * 1000)
        counts = await store.event_counts_since(principal.tenant_id, hours=24)
        return OpsSummary(
            window="24h",
            runs_total=len(rows),
            runs_running=sum(1 for row in rows if row["status"] in {"queued", "running"}),
            by_reason=reasons,
            latency_ms={
                "p50": percentile(durations, 50),
                "p95": percentile(durations, 95),
                "p99": percentile(durations, 99),
            },
            handoffs=totals["handoffs"],
            worker_retries=totals["retries"],
            policy_denials=counts["policy_denials"],
            loop_detections=counts["loop_detections"],
            injection_flags=totals["injection_flags"],
            tokens_total=totals["tokens"],
            estimated_cost_usd=round(cost, 6),
        )

    return app


# Module-level ASGI app for uvicorn app.main:app (settings come from the environment at startup).
app = create_app()
