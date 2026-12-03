import pytest
from pydantic import ValidationError

from app.contracts import Principal, Proposal, RunCreate, role_at_least


def body(**overrides):
    data = {
        "tenant_id": "learning-lab",
        "caller_id": "local-operator",
        "purpose": "Answer a question",
        "task": "How is leave accrued?",
    }
    data.update(overrides)
    return data


def test_defaults_are_inside_the_documented_ranges():
    run = RunCreate(**body())
    assert (run.step_budget, run.handoff_budget, run.deadline_seconds, run.max_retries) == (6, 5, 10.0, 2)


@pytest.mark.parametrize(
    "field,value",
    [
        ("step_budget", 0),
        ("step_budget", 13),
        ("handoff_budget", 9),
        ("deadline_seconds", 31),
        ("max_retries", 4),
        ("token_budget", 499),
    ],
)
def test_out_of_range_budgets_are_rejected(field, value):
    with pytest.raises(ValidationError):
        RunCreate(**body(**{field: value}))


def test_budget_edges_are_inclusive():
    run = RunCreate(**body(step_budget=12, handoff_budget=1, deadline_seconds=1.0, max_retries=0))
    assert run.step_budget == 12 and run.handoff_budget == 1


def test_unknown_request_fields_are_rejected():
    with pytest.raises(ValidationError):
        RunCreate(**body(role="steward"))


def test_proposal_cannot_carry_identity_fields():
    with pytest.raises(ValidationError):
        Proposal(action="route", worker="researcher", tenant_id="other")


def test_principal_rejects_bad_tenant_pattern():
    with pytest.raises(ValidationError):
        Principal(tenant_id="bad tenant!", caller_id="ok", role="reader")


def test_role_order_is_reader_operator_steward():
    assert role_at_least("steward", "operator")
    assert role_at_least("operator", "operator")
    assert not role_at_least("reader", "operator")
