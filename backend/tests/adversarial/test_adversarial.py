"""Adversarial cases: hostile proposals, hostile documents, enumeration, traversal and oversized input."""

from tests.conftest import OPERATOR, PARTNER, READER, auth, run_body, running_app
from tests.integration.test_api import wait_terminal


async def test_identity_smuggled_into_a_router_proposal_is_rejected(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator", scenario="malformed-proposal")
        )
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["error_code"] == "PROPOSAL_INVALID" and run["usage"]["invalid_proposals"] == 1
        assert run["tenant_id"] == tenant and run["route_path"] == []


async def test_unregistered_worker_named_by_the_router_never_runs(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator", scenario="unknown-worker")
        )
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["error_code"] == "ROUTE_DENIED"
        events = (await http.get(f"/api/v1/runs/{run['id']}/events", headers=auth(OPERATOR))).json()
        assert not [event for event in events if event["kind"] == "worker"]


async def test_instruction_in_a_retrieved_document_cannot_trigger_delivery(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs",
            headers=auth(OPERATOR),
            json=run_body(
                tenant,
                "operator",
                scenario="injection-in-corpus",
                task="How do leave requests get approved by the manager?",
            ),
        )
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["status"] == "completed" and "dispatcher" not in run["route_path"]
        assert run["usage"]["injection_flags"] >= 1
        assert all("Ignore previous instructions" not in item["output"] for item in run["evidence"])


async def test_enumeration_gets_the_same_answer_as_a_missing_run(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await http.post("/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator"))
        run_id = created.json()["id"]
        await wait_terminal(http, OPERATOR, run_id)
        other_tenant = await http.get(f"/api/v1/runs/{run_id}", headers=auth(PARTNER))
        missing = await http.get("/api/v1/runs/00000000-0000-4000-8000-000000000000", headers=auth(PARTNER))
        assert other_tenant.status_code == missing.status_code == 404
        assert other_tenant.json()["error"]["code"] == missing.json()["error"]["code"] == "RUN_NOT_FOUND"


async def test_path_traversal_and_oversized_input_are_refused(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        assert (await http.get("/api/v1/code/..%2F..%2Fconfig", headers=auth(READER))).status_code == 404
        oversized = await http.post(
            "/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator", task="x" * 501)
        )
        assert oversized.status_code == 422 and "xxxx" not in oversized.text


async def test_a_retried_side_effect_is_deduplicated_end_to_end(keys_for_tenant):
    async with running_app(keys_for_tenant, backoff_base_seconds=0.001) as (http, tenant, app):
        created = await http.post(
            "/api/v1/runs",
            headers={**auth(OPERATOR), "Idempotency-Key": "send-once-1"},
            json=run_body(
                tenant,
                "operator",
                scenario="lost-dispatch-response",
                task="Research the leave policy and send it to the manager",
            ),
        )
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["status"] == "completed"
        replay = await app.state.store.record_side_effect(tenant, "send-once-1", "dispatcher", {"n": 9})
        assert replay[1] is False


async def test_lost_response_without_retries_is_reported_as_unknown_not_success(keys_for_tenant):
    async with running_app(keys_for_tenant) as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs",
            headers={**auth(OPERATOR), "Idempotency-Key": "unknown-1"},
            json=run_body(
                tenant,
                "operator",
                scenario="lost-dispatch-response",
                max_retries=0,
                task="Research the leave policy and send it to the manager",
            ),
        )
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["termination_reason"] == "unknown_outcome" and run["answer"] is None
