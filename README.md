# P25 | Supervisor Multi-Agent Pattern

A supervisor routes one task to specialist workers (researcher, analyst, writer, dispatcher). Every handoff is
gated by deny-by-default policy and bounded by step, handoff, token, retry and deadline budgets, plus a loop guard.
The UI shows the supervisor graph animating through routing decisions, gates, handoffs and each worker's output.

## Run with Docker Compose (primary path)

```bash
cp .env.example .env        # then replace every key and password with random values (openssl rand -hex 32)
docker compose up --build -d
curl -s http://127.0.0.1:5225/api/v1/session -H "X-API-Key: $(grep ^P25_OPERATOR_KEY .env | cut -d= -f2)"
```

- UI: http://127.0.0.1:5225 (connect with `P25_OPERATOR_KEY` from `.env`)
- API docs: http://127.0.0.1:5225/docs (proxied to the API; the API itself is not published)
- Readiness: `/health/ready` through the proxy
- Tests in containers: `docker compose --profile test run --rm tests` and `docker compose --profile test run --rm ui-tests`

**Status:** Docker Compose was **not run** in this build because the Docker engine did not respond
(`docker info` failed). The compose file was written and reviewed, not executed. Verification was native; see below.

## Screenshots

| Run Lab: happy path with live graph | Loop guard stops the third identical handoff |
|---|---|
| ![Run Lab](docs/screenshots/run-lab.png) | ![Loop guard](docs/screenshots/loop-guard.png) |

| Retries within the limit | Dispatch with an Idempotency-Key |
|---|---|
| ![Retries](docs/screenshots/budgets-and-retries.png) | ![Dispatch](docs/screenshots/dispatch.png) |

| Runs and event trail | Operations |
|---|---|
| ![Runs](docs/screenshots/runs-trace.png) | ![Operations](docs/screenshots/operations.png) |

| Knowledge Base | Code Explained |
|---|---|
| ![About](docs/screenshots/knowledge-base.png) | ![Code](docs/screenshots/code-explained.png) |

| API Explorer | Check My Understanding |
|---|---|
| ![API](docs/screenshots/api-explorer.png) | ![Quiz](docs/screenshots/understanding.png) |

Phone width: ![Mobile](docs/screenshots/mobile.png)

## What it does

1. A supervisor node proposes the next step: a worker name and instruction, or finish. The proposal must match a strict schema; identity fields are rejected.
2. The gate checks it: the worker is registered, the caller's role allows it, a side effect has an Idempotency-Key, evidence exists before the writer, and the same handoff has not repeated a third time.
3. The worker runs with a per-attempt timeout and bounded retries. Worker output is untrusted and stored as evidence.
4. The answer comes only from the writer, and only from gathered evidence.
5. Every step is an ordered event. The run ends with one termination reason.

Scenarios (13, versioned in `backend/app/fixtures/scenarios.json`) cover the happy path, arithmetic, delivery,
retries, timeouts, lost replies, loops, runaway budgets, unknown workers, premature writers, malformed proposals,
injected documents and no-evidence runs.

## Local development (native, without Docker)

```bash
# backend (Python 3.11+), against a PostgreSQL 16 or 17 database
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -e '.[test]'
export DATABASE_URL=postgresql+asyncpg://user:pass@127.0.0.1:5432/p25
export AUTH_KEYS='{"<32+ char key>":{"tenant_id":"learning-lab","caller_id":"local-operator","role":"operator"}}'
uvicorn app.main:app --host 127.0.0.1 --port 8225

# frontend
cd frontend && npm install
P25_API_PORT=8225 npm run dev        # or: npm run build && P25_API_PORT=8225 npm run preview  (port 5225 for e2e)
```

## Tests

```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://user:pass@127.0.0.1:5432/p25_test python -m pytest   # 94 tests
cd ../frontend && npm run build && npm test                                                  # tsc, Vitest
P25_OPERATOR_KEY=<key> node node_modules/@playwright/test/cli.js test                       # e2e + screenshots
```

The database must be named `p25_test*`; the fixtures refuse any other name.

## Security and troubleshooting

- Auth: `X-API-Key` maps to tenant, caller and role through `AUTH_KEYS`. Keys live in `.env` (never committed; mode 600).
- Roles: reader reads; operator starts and cancels runs; steward reads `/metrics`.
- Tenant isolation: other tenants' runs return the same 404 as missing ones.
- Threat model: `security/threat-model.md`. Architecture: `docs/architecture.md`. ADR: `docs/ADR/`.
- Troubleshooting:
  - `AUTH_KEYS` errors at start: every key must be at least 32 characters and must not start with `replace-`.
  - `DATABASE_UNAVAILABLE` on `/health/ready`: check `DATABASE_URL` and that PostgreSQL accepts connections.
  - Vitest quiz suite does not load from a path containing `:`: run Vitest from a colon-free copy (done in verification).
  - Run stuck in `queued` after a restart: restarts mark active runs `failed` with `RUN_INTERRUPTED`.

## Known limitations and deferred controls

- Azure OpenAI router is implemented behind the provider protocol. **Not verified live** (Azure was unreachable).
- The fixture router is rule-based. It proves the gates and bounds, not routing quality.
- No durable checkpointing: runs cannot resume after a restart.
- No MCP server/client and no A2A cards; workers are in-process.
- No load test or scenario regression benchmark is published; the PRD's latency targets are not claimed.
- No production key management, rate limiting per key, or certified security review.
- Azure Bicep (`deploy/azure/main.bicep`) is a reference template and was not deployed or validated.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p25
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
