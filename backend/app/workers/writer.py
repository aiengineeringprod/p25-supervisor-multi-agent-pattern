"""Writer: composes the answer from evidence gathered by other workers. It refuses to answer without evidence."""

from .base import WorkerContext, WorkerOutput, WorkerSpec

EVIDENCE_WORKERS = frozenset({"researcher", "analyst"})


def _first_sentences(text: str) -> list[str]:
    """One sentence per evidence line. Lines look like "[doc-id] text" or "expression = value"."""
    sentences = []
    for line in text.splitlines():
        body = line.split("] ", 1)[-1].strip()
        end = body.find(". ")
        if body:
            sentences.append(body if end < 0 else body[: end + 1])
    return sentences


async def run(context: WorkerContext) -> WorkerOutput:
    if context.scenario.get("writer_requests_more"):
        return WorkerOutput(
            status="needs_more_evidence", output="The gathered evidence is not enough for a complete answer."
        )
    usable = [
        item
        for item in context.evidence
        if item["worker"] in EVIDENCE_WORKERS and item["status"] == "ok" and item["output"]
    ]
    if not usable:
        return WorkerOutput(status="no_evidence", output="No supported evidence was gathered.")
    parts = [sentence for item in usable for sentence in _first_sentences(item["output"])]
    citations = [citation for item in usable for citation in item["citations"]]
    answer = "Answer from the evidence: " + " ".join(parts)
    return WorkerOutput(status="ok", output=answer[:1000], citations=citations)


SPEC = WorkerSpec(
    name="writer",
    description="Composes the answer from researcher and analyst evidence. Refuses to answer without evidence.",
    required_role="reader",
    side_effect=False,
    requires_idempotency_key=False,
    requires_evidence=True,
    run=run,
)
