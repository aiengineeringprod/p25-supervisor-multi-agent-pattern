"""Versioned API and domain contracts. Extra fields are rejected everywhere.

A supervisor proposal uses `Proposal`, which forbids identity fields: tenant, caller and role come only from the
authenticated credential, never from model output.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

API_VERSION = "v1"
POLICY_VERSION = "routing-policy-2026.12-v1"
TENANT_PATTERN = r"^[A-Za-z0-9._-]{1,80}$"
CALLER_PATTERN = r"^[A-Za-z0-9._@-]{1,80}$"


class Role(StrEnum):
    READER = "reader"
    OPERATOR = "operator"
    STEWARD = "steward"


ROLE_ORDER: tuple[Role, ...] = (Role.READER, Role.OPERATOR, Role.STEWARD)


def role_at_least(role: str, required: str) -> bool:
    return ROLE_ORDER.index(Role(role)) >= ROLE_ORDER.index(Role(required))


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant_id: str = Field(pattern=TENANT_PATTERN)
    caller_id: str = Field(pattern=CALLER_PATTERN)
    role: Role


class TerminationReason(StrEnum):
    COMPLETED = "completed"
    BUDGET_EXHAUSTED = "budget_exhausted"
    LOOP_DETECTED = "loop_detected"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    POLICY_DENIED = "policy_denied"
    DEPENDENCY_FAILED = "dependency_failed"
    UNKNOWN_OUTCOME = "unknown_outcome"
    VALIDATION_FAILED = "validation_failed"
    INTERNAL_FAILURE = "internal_failure"


class RunCreate(BaseModel):
    """Request to start one supervised run. Budgets are explicit and capped server-side."""

    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(pattern=TENANT_PATTERN, examples=["learning-lab"])
    caller_id: str = Field(pattern=CALLER_PATTERN, examples=["local-operator"])
    purpose: str = Field(min_length=5, max_length=200, examples=["Answer a leave-policy question"])
    task: str = Field(min_length=3, max_length=500, examples=["How is annual leave accrued?"])
    scenario: str = Field(default="research-and-write", pattern=r"^[a-z0-9-]{3,64}$", examples=["research-and-write"])
    step_budget: int = Field(default=6, ge=1, le=12, description="Maximum supervisor decisions in one run.")
    handoff_budget: int = Field(default=5, ge=1, le=8, description="Maximum worker handoffs in one run.")
    token_budget: int = Field(default=6000, ge=500, le=20000, description="Maximum supervisor model tokens.")
    deadline_seconds: float = Field(default=10.0, ge=1.0, le=30.0, description="Wall-clock deadline for the run.")
    max_retries: int = Field(default=2, ge=0, le=3, description="Retries per worker handoff after the first attempt.")
    correlation_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{1,64}$")


class BudgetUsage(BaseModel):
    steps: int = 0
    handoffs: int = 0
    retries: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    invalid_proposals: int = 0
    policy_denials: int = 0
    injection_flags: int = 0
    elapsed_ms: int = 0


class BudgetLimits(BaseModel):
    step_budget: int
    handoff_budget: int
    token_budget: int
    deadline_seconds: float
    max_retries: int


class EvidenceView(BaseModel):
    """Output of one worker. `output` is untrusted text: it is shown as data, never executed."""

    worker: str
    status: Literal["ok", "needs_more_evidence", "no_evidence"]
    output: str
    citations: list[str] = []
    sha256: str
    trust: Literal["untrusted"] = "untrusted"


class RunView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    tenant_id: str
    caller_id: str
    purpose: str
    scenario: str
    task_preview: str
    status: Literal["queued", "running", "completed", "failed"]
    termination_reason: TerminationReason | None = None
    error_code: str | None = None
    error_message: str | None = None
    answer: str | None = None
    citations: list[str] = []
    route_path: list[str] = []
    evidence: list[EvidenceView] = []
    limits: BudgetLimits
    usage: BudgetUsage
    estimated_cost_usd: float
    idempotency_key: str | None = None
    correlation_id: str
    trace_id: str
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    policy_version: str = POLICY_VERSION


class EventView(BaseModel):
    """One step of the supervised run: a routing decision, a policy gate, a handoff, a worker attempt or a guard."""

    seq: int
    span_id: str
    kind: Literal["route", "policy", "handoff", "worker", "guard", "finish"]
    actor: str
    subject: str
    outcome: Literal["proposed", "allowed", "denied", "ok", "retried", "timeout", "error", "unknown", "recorded"]
    summary: str
    detail: dict[str, Any] = {}
    offset_ms: int
    duration_ms: int
    created_at: datetime


class WorkerView(BaseModel):
    name: str
    description: str
    required_role: Role
    side_effect: bool
    requires_idempotency_key: bool
    requires_evidence: bool


class ScenarioView(BaseModel):
    name: str
    version: str
    description: str
    sample_task: str
    expected_reason: TerminationReason
    scripted_router: bool


class OpsSummary(BaseModel):
    window: str
    runs_total: int
    runs_running: int
    by_reason: dict[str, int]
    latency_ms: dict[str, float]
    handoffs: int
    worker_retries: int
    policy_denials: int
    loop_detections: int
    injection_flags: int
    tokens_total: int
    estimated_cost_usd: float


class Proposal(BaseModel):
    """Shape of a supervisor proposal. Unknown keys (including tenant_id, caller_id, role) are rejected."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["route", "finish"]
    worker: str | None = Field(default=None, max_length=40)
    input: str | None = Field(default=None, max_length=500)
    reason: str | None = Field(default=None, max_length=120, description="Short routing label for the audit trail.")


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str


class SessionView(BaseModel):
    tenant_id: str
    caller_id: str
    role: Role
    provider: str
    fault_injection: bool
    policy_version: str
    api_version: str = API_VERSION


class CancelResponse(BaseModel):
    run_id: str
    cancel_requested: bool
    status: str
