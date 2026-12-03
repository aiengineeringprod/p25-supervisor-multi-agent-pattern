"""Pure budget arithmetic. Fixture token counts are approximate; provider counts are exact."""


def approximate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def estimate_cost_usd(tokens_in: int, tokens_out: int, per_1k_usd: float) -> float:
    return round((tokens_in + tokens_out) / 1000 * per_1k_usd, 8)


def can_afford(tokens_used: int, reserve: int, token_budget: int) -> bool:
    """A call may start only if its reserved estimate still fits the token budget."""
    return tokens_used + reserve <= token_budget


def remaining_seconds(deadline_monotonic: float, now: float) -> float:
    return max(0.0, deadline_monotonic - now)
