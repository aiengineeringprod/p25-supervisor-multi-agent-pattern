"""The supervisor's routing policy (deterministic, rule-based). The fixture router applies it.

Rules, in order:
1. If the writer asked for more evidence, go back to the researcher with the same task.
2. With no evidence yet: arithmetic goes to the analyst, anything else to the researcher.
3. If the researcher found nothing, finish. The finish gate then refuses, because nothing supports an answer.
4. With evidence but no draft: write the answer.
5. If the task asks for delivery and nothing was dispatched yet: dispatch the draft.
6. Otherwise finish.

Retrieved text is never read by these rules, so an instruction inside a document cannot change the route.
"""

import re
from typing import Any

from ..workers.analyst import extract_expression, is_arithmetic_request

SEND_PATTERN = re.compile(r"\b(send|notify|dispatch|email)\b", re.IGNORECASE)


def _route(worker: str, instruction: str, reason: str) -> dict[str, Any]:
    return {"action": "route", "worker": worker, "input": instruction[:500], "reason": reason}


def _finish(reason: str) -> dict[str, Any]:
    return {"action": "finish", "reason": reason}


def decide(
    task: str, evidence: list[dict[str, Any]], last_worker: str | None, last_status: str | None
) -> dict[str, Any]:
    def has_ok(worker: str) -> bool:
        return any(item["worker"] == worker and item["status"] == "ok" for item in evidence)

    if last_worker == "writer" and last_status == "needs_more_evidence":
        return _route("researcher", task, "writer asked for more evidence")
    if not evidence:
        if is_arithmetic_request(task):
            return _route("analyst", extract_expression(task) or task, "arithmetic request")
        return _route("researcher", task, "knowledge lookup")
    if last_worker == "researcher" and last_status == "no_evidence":
        return _finish("no supported evidence in the corpus")
    if not has_ok("writer"):
        if has_ok("researcher") or has_ok("analyst"):
            return _route("writer", "Compose the answer from the evidence.", "evidence is ready")
        return _finish("no usable evidence")
    if SEND_PATTERN.search(task) and not has_ok("dispatcher"):
        return _route("dispatcher", "Send the drafted answer.", "task asks for delivery")
    return _finish("answer drafted")
