"""Researcher: read-only keyword retrieval over the tenant-neutral policy corpus. Retrieved text is untrusted."""

import re
from functools import lru_cache

from ..fixtures import load_json
from ..untrusted import sanitize
from .base import WorkerContext, WorkerOutput, WorkerSpec

STOPWORDS = frozenset(
    {
        "what",
        "which",
        "when",
        "does",
        "that",
        "this",
        "with",
        "from",
        "have",
        "many",
        "send",
        "summary",
        "manager",
        "research",
        "policy",
        "about",
        "into",
        "your",
        "their",
        "there",
    }
)


@lru_cache(maxsize=1)
def corpus() -> tuple[dict[str, str], ...]:
    return tuple(load_json("corpus.json")["documents"])


def _terms(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]{4,}", text.lower()) if word not in STOPWORDS}


def retrieve(task: str, limit: int = 2) -> list[dict[str, str]]:
    """Keeps the best-matching documents. When the best match has two or more shared terms, only ties with it count,
    so a single shared word such as "annual" cannot make an unrelated document evidence."""
    wanted = _terms(task)
    scored = []
    for document in corpus():
        overlap = len(wanted & _terms(document["title"] + " " + document["text"]))
        if overlap:
            scored.append((overlap, document["id"], document))
    if not scored:
        return []
    scored.sort(key=lambda item: (-item[0], item[1]))
    best = scored[0][0]
    threshold = best if best >= 2 else 1
    return [document for score, _, document in scored if score >= threshold][:limit]


async def run(context: WorkerContext) -> WorkerOutput:
    documents = retrieve(context.task)
    if not documents:
        return WorkerOutput(status="no_evidence", output="No corpus passage matches this task.")
    lines: list[str] = []
    flagged = 0
    for document in documents:
        clean, removed = sanitize(document["text"])
        flagged += removed
        lines.append(f"[{document['id']}] {clean}")
    return WorkerOutput(
        status="ok", output="\n".join(lines), citations=[document["id"] for document in documents], flagged=flagged
    )


SPEC = WorkerSpec(
    name="researcher",
    description="Read-only keyword retrieval over the policy corpus. Instruction-like sentences are removed.",
    required_role="reader",
    side_effect=False,
    requires_idempotency_key=False,
    requires_evidence=False,
    run=run,
)
