"""Bounded handoffs: no route can loop forever. Each run stops on a budget, a loop guard or a deadline."""

import asyncio

from app.providers.base import RouteResult
from tests.support import MemorySink, make_deps, make_state, run_graph


class ScriptedRouter:
    """Always proposes the same handoff, or a new one each time. Used to prove the bounds hold."""

    name = "scripted-test-router"

    def __init__(self, proposal_for, tokens=10):
        self.proposal_for = proposal_for
        self.tokens = tokens
        self.calls = 0

    async def propose(self, scenario, request):
        self.calls += 1
        return RouteResult(
            proposal=self.proposal_for(request.step_index), tokens_in=self.tokens, tokens_out=self.tokens
        )


def same_handoff(_step):
    return {"action": "route", "worker": "researcher", "input": "Find leave policy"}


def new_handoff_each_time(step):
    return {"action": "route", "worker": "researcher", "input": f"Find leave policy variant {step}"}


def test_identical_handoffs_are_stopped_by_the_loop_guard_after_two_repeats():
    router = ScriptedRouter(same_handoff)
    final = asyncio.run(run_graph(make_state(task="How is annual leave accrued?"), make_deps(router=router)))
    assert final["terminal"]["reason"] == "loop_detected"
    assert final["route_path"] == ["researcher", "researcher"]
    assert router.calls == 3


def test_ping_pong_between_researcher_and_writer_is_a_bounded_loop():
    final = asyncio.run(
        run_graph(make_state(task="How is annual leave accrued?", scenario="ping-pong-loop"), make_deps())
    )
    assert final["terminal"]["reason"] == "loop_detected"
    assert final["route_path"] == ["researcher", "writer", "researcher", "writer"]
    assert final["usage"]["handoffs"] == 4


def test_handoff_budget_stops_a_router_that_keeps_finding_new_work():
    router = ScriptedRouter(new_handoff_each_time)
    final = asyncio.run(
        run_graph(make_state(task="How is annual leave accrued?", handoff_budget=2), make_deps(router=router))
    )
    assert final["terminal"] == {
        "reason": "budget_exhausted",
        "error_code": "HANDOFF_BUDGET_EXHAUSTED",
        "message": "The run used its handoff budget of 2.",
    }
    assert len(final["route_path"]) == 2


def test_step_budget_stops_a_router_before_the_handoff_budget_is_spent():
    router = ScriptedRouter(new_handoff_each_time)
    final = asyncio.run(
        run_graph(
            make_state(task="How is annual leave accrued?", step_budget=2, handoff_budget=8), make_deps(router=router)
        )
    )
    assert final["terminal"]["error_code"] == "STEP_BUDGET_EXHAUSTED"
    assert router.calls == 2 and len(final["route_path"]) == 2


def test_runaway_scenario_is_bounded_by_default_budgets():
    final = asyncio.run(
        run_graph(make_state(task="How is annual leave accrued?", scenario="runaway-budget"), make_deps())
    )
    assert final["terminal"]["reason"] == "budget_exhausted"
    assert len(final["route_path"]) <= 5


def test_token_budget_stops_the_next_model_call_before_it_is_made():
    router = ScriptedRouter(new_handoff_each_time, tokens=200)
    final = asyncio.run(
        run_graph(make_state(task="How is annual leave accrued?", token_budget=500), make_deps(router=router))
    )
    assert final["terminal"]["error_code"] == "TOKEN_BUDGET_EXHAUSTED"
    assert router.calls == 1  # 400 spent + 300 reserve would exceed 500, so the second call never starts


def test_every_bounded_run_leaves_an_ordered_event_trail():
    sink = MemorySink()
    router = ScriptedRouter(same_handoff)
    final = asyncio.run(run_graph(make_state(task="How is annual leave accrued?"), make_deps(sink, router=router)))
    seqs = [event["seq"] for event in sink.events[final["run_id"]]]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert sink.events[final["run_id"]][-1]["kind"] == "finish"
