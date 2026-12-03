import asyncio

from app.config import Settings
from app.contracts import Principal
from app.fixtures import load_json
from app.providers import build_router
from app.providers.base import RouteRequest
from app.providers.fixture import FixtureRouter


def request(step=1, task="How is annual leave accrued?"):
    return RouteRequest(task=task, purpose="Answer a question", step_index=step, workers=["researcher"])


def test_fixture_router_is_the_default_and_is_deterministic():
    settings = Settings(database_url="x", auth_keys={"k" * 32: Principal(tenant_id="t", caller_id="c", role="reader")})
    assert isinstance(build_router(settings), FixtureRouter)
    first = asyncio.run(FixtureRouter().propose({}, request()))
    second = asyncio.run(FixtureRouter().propose({}, request()))
    assert (
        first.proposal
        == second.proposal
        == {
            "action": "route",
            "worker": "researcher",
            "input": "How is annual leave accrued?",
            "reason": "knowledge lookup",
        }
    )


def test_scripted_scenarios_replay_their_script_and_repeat_the_last_step():
    scenario = load_json("scenarios.json")["scenarios"]["unknown-worker"]
    result = asyncio.run(FixtureRouter().propose(scenario, request(step=4)))
    assert result.proposal["worker"] == "shell-exec"


def test_vary_input_makes_every_step_distinct():
    scenario = load_json("scenarios.json")["scenarios"]["runaway-budget"]
    first = asyncio.run(FixtureRouter().propose(scenario, request(step=1)))
    third = asyncio.run(FixtureRouter().propose(scenario, request(step=3)))
    assert first.proposal["input"] != third.proposal["input"]
