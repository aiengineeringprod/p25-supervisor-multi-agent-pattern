from app.budget import approximate_tokens, can_afford, estimate_cost_usd, remaining_seconds


def test_token_estimate_is_never_zero():
    assert approximate_tokens("") == 1
    assert approximate_tokens("x" * 400) == 100


def test_affordability_boundary_is_inclusive():
    assert can_afford(tokens_used=5700, reserve=300, token_budget=6000)
    assert not can_afford(tokens_used=5701, reserve=300, token_budget=6000)


def test_cost_is_per_thousand_tokens_and_remaining_time_never_negative():
    assert estimate_cost_usd(500, 500, 0.002) == 0.002
    assert remaining_seconds(deadline_monotonic=5.0, now=9.0) == 0.0
