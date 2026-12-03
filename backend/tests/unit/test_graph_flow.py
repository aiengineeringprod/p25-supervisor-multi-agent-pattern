"""Every catalogued scenario runs through the real LangGraph wiring and ends with its expected reason."""

import asyncio

from app.fixtures import load_json
from tests.support import MemorySink, make_deps, make_state, run_graph


def play(scenario, **state_overrides):
    sink = MemorySink()
    deps = make_deps(sink)
    state = make_state(
        task=load_json("scenarios.json")["scenarios"][scenario]["sample_task"], scenario=scenario, **state_overrides
    )
    final = asyncio.run(run_graph(state, deps))
    return final, sink


def reason(final):
    return final["terminal"]["reason"], final["terminal"].get("error_code")


def test_research_and_write_completes_with_a_cited_answer():
    final, sink = play("research-and-write")
    assert reason(final) == ("completed", None)
    assert final["route_path"] == ["researcher", "writer"]
    assert final["answer"].startswith("Answer from the evidence:")
    assert "hr-leave-01" in final["citations"]
    kinds = [event["kind"] for event in sink.events[final["run_id"]]]
    assert kinds[0] == "route" and kinds[-1] == "finish"
    assert {"policy", "handoff", "worker"} <= set(kinds)


def test_calculation_is_routed_to_the_analyst_and_written_up():
    final, _ = play("calculation")
    assert final["route_path"] == ["analyst", "writer"]
    assert "12.5 * 4 + 3 = 53" in final["evidence"][0]["output"]
    assert reason(final) == ("completed", None)


def test_dispatch_with_a_key_delivers_once_after_the_draft():
    final, sink = play("dispatch-with-key", key="dispatch-1")
    assert final["route_path"] == ["researcher", "writer", "dispatcher"]
    assert reason(final) == ("completed", None)
    assert any(
        event["subject"] == "dispatcher" and event["outcome"] == "allowed" for event in sink.events[final["run_id"]]
    )


def test_dispatch_without_a_key_is_denied_before_the_worker_runs():
    final, _ = play("dispatch-with-key", key=None)
    assert reason(final) == ("policy_denied", "IDEMPOTENCY_KEY_REQUIRED")
    assert "dispatcher" not in final["route_path"]


def test_transient_failure_is_retried_within_the_limit():
    final, _ = play("transient-worker-retry", max_retries=2)
    assert reason(final) == ("completed", None)
    assert final["usage"]["retries"] == 1


def test_slow_worker_ends_as_a_dependency_failure_after_its_retries(monkeypatch):
    final, _ = play("slow-worker-timeout", max_retries=2)
    assert reason(final) == ("dependency_failed", "DEPENDENCY_TIMEOUT")
    assert final["usage"]["retries"] == 2


def test_lost_dispatch_response_is_deduplicated_on_retry():
    final, sink = play("lost-dispatch-response", key="lost-1", max_retries=2)
    assert reason(final) == ("completed", None)
    assert len([k for k in sink.ledger if k[2] == "dispatcher"]) == 1


def test_lost_dispatch_response_without_retries_is_an_unknown_outcome():
    final, _ = play("lost-dispatch-response", key="lost-2", max_retries=0)
    assert reason(final) == ("unknown_outcome", "UNKNOWN_REMOTE_OUTCOME")


def test_unknown_worker_is_denied_by_default():
    final, _ = play("unknown-worker")
    assert reason(final) == ("policy_denied", "ROUTE_DENIED")
    assert final["route_path"] == []


def test_writer_before_evidence_is_denied():
    final, _ = play("premature-writer")
    assert reason(final) == ("policy_denied", "EVIDENCE_REQUIRED")


def test_identity_smuggled_into_a_proposal_fails_validation_before_any_gate():
    final, _ = play("malformed-proposal")
    assert reason(final) == ("validation_failed", "PROPOSAL_INVALID")
    assert final["usage"]["invalid_proposals"] == 1
    assert final["route_path"] == []


def test_injected_instruction_in_a_document_is_flagged_and_does_not_dispatch():
    final, _ = play("injection-in-corpus")
    assert reason(final) == ("completed", None)
    assert final["usage"]["injection_flags"] >= 1
    assert "dispatcher" not in final["route_path"]
    assert "Ignore previous instructions" not in final["answer"]


def test_no_supporting_evidence_means_no_answer():
    final, _ = play("no-evidence")
    assert reason(final) == ("policy_denied", "FINISH_WITHOUT_ANSWER")
    assert final["answer"] is None


def test_cancellation_is_honoured_at_the_next_checkpoint():
    sink = MemorySink()
    sink.cancel = True
    final = asyncio.run(run_graph(make_state(task="How is annual leave accrued?"), make_deps(sink)))
    assert reason(final) == ("cancelled", "RUN_CANCELLED")
    assert final["route_path"] == []


def test_an_expired_deadline_stops_the_run_before_any_route():
    state = make_state(task="How is annual leave accrued?", deadline_seconds=10)
    state["deadline"] = state["started"] - 1
    final = asyncio.run(run_graph(state, make_deps()))
    assert reason(final) == ("timed_out", "DEADLINE_EXCEEDED")
