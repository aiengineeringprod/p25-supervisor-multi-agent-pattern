"""Deterministic fixture router. Offline, free and repeatable: it applies the routing policy, or a scenario script."""

import copy
from typing import Any

from ..budget import approximate_tokens
from ..supervisor.routing_policy import decide
from .base import RouteRequest, RouteResult


class FixtureRouter:
    name = "fixture-routing-policy"

    async def propose(self, scenario: dict[str, Any], request: RouteRequest) -> RouteResult:
        script = scenario.get("router_script")
        if script:
            proposal = copy.deepcopy(script[min(request.step_index - 1, len(script) - 1)])
            if scenario.get("vary_input") and proposal.get("input"):
                proposal["input"] = f"{proposal['input']} (pass {request.step_index})"
        else:
            proposal = decide(request.task, request.evidence, request.last_worker, request.last_status)
        prompt_text = request.task + " " + " ".join(str(item) for item in request.evidence)
        return RouteResult(
            proposal=proposal,
            tokens_in=approximate_tokens(prompt_text),
            tokens_out=approximate_tokens(str(proposal)),
        )
