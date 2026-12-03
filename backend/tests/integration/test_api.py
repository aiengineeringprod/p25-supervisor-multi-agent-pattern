"""HTTP contract tests against a real PostgreSQL database (TEST_DATABASE_URL, database p25_test*)."""

import asyncio
from uuid import uuid4

import pytest

from tests.conftest import OPERATOR, PARTNER, READER, STEWARD, auth, run_body, running_app

TERMINAL = {"completed", "failed"}


async def wait_terminal(http, key: str, run_id: str) -> dict:
    for _ in range(400):
        body = (await http.get(f"/api/v1/runs/{run_id}", headers=auth(key))).json()
        if body["status"] in TERMINAL:
            return body
        await asyncio.sleep(0.05)
    raise AssertionError("run did not finish")


@pytest.fixture
def app_factory(keys_for_tenant):
    def factory(**overrides):
        return running_app(keys_for_tenant, **overrides)

    return factory


async def test_health_and_openapi_documentation_are_served(app_factory):
    async with app_factory() as (http, _, _):
        assert (await http.get("/health/live")).json()["status"] == "alive"
        assert (await http.get("/health/ready")).json() == {"status": "ready"}
        schema = (await http.get("/openapi.json")).json()
        assert schema["info"]["title"].startswith("P25")
        assert "/api/v1/runs/{run_id}/events" in schema["paths"]
        for path_item in schema["paths"].values():
            for operation in path_item.values():
                assert operation.get("summary"), "every operation needs a summary"


async def test_missing_or_wrong_key_is_unauthenticated_with_a_request_id(app_factory):
    async with app_factory() as (http, _, _):
        response = await http.get("/api/v1/session")
        assert response.status_code == 401
        body = response.json()
        assert body["error"]["code"] == "AUTHENTICATION_REQUIRED" and body["request_id"]
        assert (await http.get("/api/v1/session", headers=auth("x" * 40))).status_code == 401


async def test_session_reports_the_credential_identity(app_factory):
    async with app_factory() as (http, tenant, _):
        session = (await http.get("/api/v1/session", headers=auth(READER))).json()
        assert session["tenant_id"] == tenant and session["role"] == "reader" and session["provider"] == "fixture"


async def test_reader_can_read_but_cannot_start_a_run(app_factory):
    async with app_factory() as (http, tenant, _):
        response = await http.post("/api/v1/runs", headers=auth(READER), json=run_body(tenant, "viewer"))
        assert response.status_code == 403 and response.json()["error"]["code"] == "ROLE_REQUIRED"


async def test_body_identity_must_match_the_credential(app_factory):
    async with app_factory() as (http, _, _):
        response = await http.post("/api/v1/runs", headers=auth(OPERATOR), json=run_body("someone-else", "operator"))
        assert response.status_code == 403 and response.json()["error"]["code"] == "IDENTITY_MISMATCH"


async def test_happy_path_returns_route_path_answer_evidence_and_ordered_events(app_factory):
    async with app_factory() as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs", headers={**auth(OPERATOR), "Idempotency-Key": "happy-1"}, json=run_body(tenant, "operator")
        )
        assert created.status_code == 202 and created.json()["status"] == "queued"
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["status"] == "completed" and run["termination_reason"] == "completed"
        assert run["route_path"] == ["researcher", "writer"]
        assert run["answer"].startswith("Answer from the evidence:")
        assert run["evidence"][0]["trust"] == "untrusted"
        events = (await http.get(f"/api/v1/runs/{run['id']}/events", headers=auth(OPERATOR))).json()
        assert [event["seq"] for event in events] == sorted(event["seq"] for event in events)
        kinds = {event["kind"] for event in events}
        assert {"route", "policy", "handoff", "worker", "finish"} <= kinds


async def test_idempotent_replay_returns_the_same_run_and_conflicts_on_a_different_body(app_factory):
    async with app_factory() as (http, tenant, _):
        headers = {**auth(OPERATOR), "Idempotency-Key": "replay-1"}
        first = await http.post("/api/v1/runs", headers=headers, json=run_body(tenant, "operator"))
        again = await http.post("/api/v1/runs", headers=headers, json=run_body(tenant, "operator"))
        assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
        changed = await http.post(
            "/api/v1/runs", headers=headers, json=run_body(tenant, "operator", task="Another question entirely")
        )
        assert changed.status_code == 409 and changed.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_unknown_scenario_is_not_found(app_factory):
    async with app_factory() as (http, tenant, _):
        response = await http.post(
            "/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator", scenario="no-such-case")
        )
        assert response.status_code == 404 and response.json()["error"]["code"] == "SCENARIO_NOT_FOUND"


async def test_out_of_range_budget_is_rejected_without_echoing_the_value(app_factory):
    async with app_factory() as (http, tenant, _):
        response = await http.post(
            "/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator", step_budget=13)
        )
        error = response.json()["error"]
        assert response.status_code == 422 and error["code"] == "VALIDATION_FAILED"
        assert "step_budget" in error["message"] and "13" not in error["message"]


async def test_dispatch_without_an_idempotency_key_is_denied_and_recorded(app_factory):
    async with app_factory() as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs",
            headers=auth(OPERATOR),
            json=run_body(
                tenant,
                "operator",
                scenario="dispatch-with-key",
                task="Research the leave policy and send it to the manager",
            ),
        )
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["status"] == "failed" and run["termination_reason"] == "policy_denied"
        assert run["error_code"] == "IDEMPOTENCY_KEY_REQUIRED"
        assert "dispatcher" not in run["route_path"]


async def test_other_tenants_cannot_see_list_cancel_or_address_a_run(app_factory):
    async with app_factory() as (http, tenant, _):
        created = await http.post("/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator"))
        run_id = created.json()["id"]
        await wait_terminal(http, OPERATOR, run_id)
        assert (await http.get(f"/api/v1/runs/{run_id}", headers=auth(PARTNER))).status_code == 404
        assert (await http.get(f"/api/v1/runs/{run_id}/events", headers=auth(PARTNER))).status_code == 404
        assert (await http.post(f"/api/v1/runs/{run_id}/cancel", headers=auth(PARTNER))).status_code == 404
        listed = (await http.get("/api/v1/runs", headers=auth(PARTNER))).json()
        assert all(item["id"] != run_id for item in listed)


async def test_cancelling_a_finished_run_conflicts_and_a_reader_cannot_cancel(app_factory):
    async with app_factory() as (http, tenant, _):
        created = await http.post("/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator"))
        run_id = created.json()["id"]
        await wait_terminal(http, OPERATOR, run_id)
        assert (await http.post(f"/api/v1/runs/{run_id}/cancel", headers=auth(OPERATOR))).status_code == 409
        assert (await http.post(f"/api/v1/runs/{run_id}/cancel", headers=auth(READER))).status_code == 403


async def test_cancel_request_on_an_active_run_is_accepted(app_factory):
    async with app_factory(attempt_timeout_seconds=0.3) as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs",
            headers=auth(OPERATOR),
            json=run_body(tenant, "operator", scenario="slow-worker-timeout", max_retries=3),
        )
        cancel = await http.post(f"/api/v1/runs/{created.json()['id']}/cancel", headers=auth(OPERATOR))
        assert cancel.status_code == 202 and cancel.json()["cancel_requested"] is True
        await wait_terminal(http, OPERATOR, created.json()["id"])


async def test_a_loop_is_reported_as_loop_detected_with_a_code(app_factory):
    async with app_factory() as (http, tenant, _):
        created = await http.post(
            "/api/v1/runs", headers=auth(OPERATOR), json=run_body(tenant, "operator", scenario="ping-pong-loop")
        )
        run = await wait_terminal(http, OPERATOR, created.json()["id"])
        assert run["termination_reason"] == "loop_detected" and run["error_code"] == "LOOP_DETECTED"
        assert run["usage"]["handoffs"] == 4
        summary = (await http.get("/api/v1/ops/summary", headers=auth(OPERATOR))).json()
        assert summary["loop_detections"] >= 1 and summary["by_reason"].get("loop_detected", 0) >= 1


async def test_metrics_are_steward_only(app_factory):
    async with app_factory() as (http, tenant, _):
        assert (await http.get("/metrics", headers=auth(OPERATOR))).status_code == 403
        metrics = await http.get("/metrics", headers=auth(STEWARD))
        assert metrics.status_code == 200 and "p25_runs" in metrics.text


async def test_code_explained_is_an_allowlist_and_never_serves_configuration(app_factory):
    async with app_factory() as (http, _, _):
        graph = (await http.get("/api/v1/code/graph", headers=auth(READER))).json()
        assert "def build_graph" in graph["source"]
        assert (await http.get("/api/v1/code/config", headers=auth(READER))).status_code == 404
        assert (await http.get("/api/v1/code/..%2Fconfig", headers=auth(READER))).status_code == 404


async def test_catalogues_and_error_envelope_are_queryable(app_factory):
    async with app_factory() as (http, _, _):
        workers = (await http.get("/api/v1/workers", headers=auth(READER))).json()
        assert {worker["name"] for worker in workers} == {"researcher", "analyst", "writer", "dispatcher"}
        scenarios = (await http.get("/api/v1/scenarios", headers=auth(READER))).json()
        assert len(scenarios) == 13 and all(item["sample_task"] for item in scenarios)
        missing = await http.get(f"/api/v1/runs/{uuid4()}", headers=auth(READER))
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "RUN_NOT_FOUND"
        summary = (await http.get("/api/v1/ops/summary", headers=auth(READER))).json()
        assert {"p50", "p95", "p99"} <= set(summary["latency_ms"])


async def test_side_effect_records_are_unique_per_tenant_and_key(app_factory):
    async with app_factory() as (http, tenant, app):
        store = app.state.store
        first = await store.record_side_effect(tenant, "outbox-1", "dispatcher", {"n": 1})
        second = await store.record_side_effect(tenant, "outbox-1", "dispatcher", {"n": 2})
        other_tenant = await store.record_side_effect(f"{tenant}-b", "outbox-1", "dispatcher", {"n": 3})
        assert first == ({"n": 1}, True) and second == ({"n": 1}, False) and other_tenant[1] is True
