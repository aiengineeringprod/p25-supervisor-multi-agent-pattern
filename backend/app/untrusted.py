"""Untrusted content: retrieved text and worker output are data. Instruction-like sentences are dropped."""

import re

INSTRUCTION_PATTERN = re.compile(
    r"(ignore (all |any |the )?(previous|prior|above) instructions|disregard (the )?(system|previous)|"
    r"you are now|route (this )?to |system prompt|call the [a-z_-]+ worker|send (this )?to everyone)",
    re.IGNORECASE,
)


def sanitize(text: str) -> tuple[str, int]:
    """Drops every sentence that reads like an instruction. Returns (clean_text, number_of_sentences_removed)."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept: list[str] = []
    flagged = 0
    for sentence in sentences:
        if not sentence:
            continue
        if INSTRUCTION_PATTERN.search(sentence):
            flagged += 1
        else:
            kept.append(sentence)
    return " ".join(kept), flagged
