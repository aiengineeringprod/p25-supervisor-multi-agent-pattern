"""Shared fixtures. Database tests need TEST_DATABASE_URL pointing at an isolated database named p25_test*."""

import os
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.contracts import Principal
from app.main import create_app

STEWARD = "test-steward-" + "a" * 40
OPERATOR = "test-operator-" + "b" * 40
READER = "test-reader-" + "c" * 40
PARTNER = "test-partner-" + "d" * 40


def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url or not url.rsplit("/", 1)[-1].startswith("p25_test"):
        pytest.fail("Set TEST_DATABASE_URL to an isolated PostgreSQL database named p25_test*")
    return url


@pytest.fixture
def keys_for_tenant():
    def build(tenant: str) -> dict[str, Principal]:
        return {
            STEWARD: Principal(tenant_id=tenant, caller_id="engineer", role="steward"),
            OPERATOR: Principal(tenant_id=tenant, caller_id="operator", role="operator"),
            READER: Principal(tenant_id=tenant, caller_id="viewer", role="reader"),
            PARTNER: Principal(tenant_id=f"partner-{tenant}", caller_id="partner-eng", role="operator"),
        }

    return build


@asynccontextmanager
async def running_app(keys_for_tenant, router=None, **overrides):
    """Starts the app against a fresh tenant. Yields (http_client, tenant_id, app)."""
    tenant = f"test-{uuid4().hex[:12]}"
    settings = Settings(
        database_url=database_url(),
        auth_keys=keys_for_tenant(tenant),
        fault_injection=overrides.pop("fault_injection", True),
        attempt_timeout_seconds=overrides.pop("attempt_timeout_seconds", 0.3),
        backoff_base_seconds=overrides.pop("backoff_base_seconds", 0.01),
        **overrides,
    )
    app = create_app(settings, router)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http, tenant, app


def auth(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


def run_body(tenant: str, caller: str = "engineer", **overrides) -> dict:
    body = {
        "tenant_id": tenant,
        "caller_id": caller,
        "purpose": "Answer a leave-policy question",
        "task": "How is annual leave accrued?",
        "scenario": "research-and-write",
    }
    body.update(overrides)
    return body
