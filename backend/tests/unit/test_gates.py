"""Deny-by-default gates and the loop guard. Pure functions, so every branch is checked directly."""

from app.supervisor.gates import MAX_IDENTICAL_HANDOFFS, evaluate_finish, evaluate_route, signature
from app.workers import WORKERS


def route(worker, *, role="operator", key="k-1", evidence=(), history=(), instruction="Find policy"):
    return evaluate_route(
        worker=worker,
        registry=WORKERS,
        principal_role=role,
        idempotency_key=key,
        evidence=list(evidence),
        history=list(history),
        instruction=instruction,
    )


OK_EVIDENCE = [{"worker": "researcher", "status": "ok"}]


def test_unknown_worker_is_denied_by_default():
    decision = route("shell-exec")
    assert decision.code == "ROUTE_DENIED" and decision.reason == "policy_denied"


def test_reader_cannot_route_to_a_worker_that_needs_operator():
    decision = route("dispatcher", role="reader", evidence=OK_EVIDENCE)
    assert decision.code == "ROLE_REQUIRED"


def test_side_effect_needs_an_idempotency_key_and_gets_one_when_present():
    assert route("dispatcher", key=None, evidence=OK_EVIDENCE).code == "IDEMPOTENCY_KEY_REQUIRED"
    assert route("dispatcher", key="k-1", evidence=OK_EVIDENCE) is None


def test_writer_needs_evidence_before_it_runs():
    assert route("writer", evidence=[]).code == "EVIDENCE_REQUIRED"
    assert route("writer", evidence=OK_EVIDENCE) is None


def test_the_same_handoff_is_allowed_twice_and_stopped_on_the_third_attempt():
    sig = signature("researcher", "Find policy")
    assert route("researcher", history=[sig] * (MAX_IDENTICAL_HANDOFFS - 1)) is None
    decision = route("researcher", history=[sig] * MAX_IDENTICAL_HANDOFFS)
    assert decision.code == "LOOP_DETECTED" and decision.reason == "loop_detected"


def test_a_different_instruction_to_the_same_worker_is_not_a_loop():
    sig = signature("researcher", "Find policy")
    assert route("researcher", history=[sig, sig], instruction="Find other text") is None


def test_finish_requires_a_writer_answer():
    assert evaluate_finish(OK_EVIDENCE).code == "FINISH_WITHOUT_ANSWER"
    assert evaluate_finish(OK_EVIDENCE + [{"worker": "writer", "status": "ok"}]) is None
    assert evaluate_finish([{"worker": "writer", "status": "needs_more_evidence"}]) is not None
