# Support Operations Agent

An AI support operations system for a B2B SaaS support team. It receives a customer request, gathers context from the CRM and the knowledge base, proposes an action and a reply, lets low-risk actions through, routes risky ones (refunds, plan downgrades, data requests) to the right person for approval, and records every step in an audit log.

> **Status: v0.1 (foundations).** The API, database, knowledge search, mock CRM, risk policy, audit log, tests and CI work today. LLM triage, approvals and the console are planned; each section below says which. See [BUILD_PLAN.md](BUILD_PLAN.md).
>
> The customer, accounts and data are **fictional**.

---

## 1. Problem

Fieldlight's support team (12 agents, ~1,600 requests a week) spends about 40% of each ticket looking things up across four tools. Refund decisions are inconsistent, Enterprise CSMs learn about plan changes after the fact, and finance found 11 refunds last quarter with no recorded reason or approver. Full detail: [CUSTOMER_PROBLEM.md](CUSTOMER_PROBLEM.md).

## 2. Existing workflow

Read the request → search the knowledge base → open the CRM → check billing → ask the billing lead in chat if the amount is large → act → write the reply → maybe leave a note. Most of the time goes to lookup and waiting, and the "why" is rarely written down.

## 3. Proposed solution

| The system does | People still do |
|---|---|
| Links the request to the customer's account | Send every reply during the pilot |
| Finds the relevant policy articles | Approve refunds over $250, Enterprise downgrades, data requests |
| Classifies the request and proposes an action *(v0.2)* | Handle security incidents, legal threats and escalations |
| Drafts a reply grounded in the articles *(v0.2)* | Change the rules |
| Decides low / high / blocked with written rules | |
| Records every step in an audit log | |

## 4. Demo

*Planned for v0.4:* a 3-minute walkthrough of one low-risk request and one $900 refund that waits for the billing lead. Until then, try the API (section 9).

## 5. Architecture

```
Request → API → Orchestrator ─┬─ Knowledge search (Postgres full-text, + pgvector in v0.2)
                               ├─ CRM client (mock)
                               └─ Claude: category, action, draft (v0.2)
                                          │
                                   Risk policy (code)
                          low → execute · high → approval · blocked → human
                                          │
                              Draft for the agent + audit log
```

Diagram, components and request lifecycle: [ARCHITECTURE.md](ARCHITECTURE.md).

## 6. Technical decisions

- **Explicit Python orchestration, not an agent framework.** The steps are known in advance and approvals can take hours, so state lives in Postgres.
- **The model proposes, code decides.** Approval rules are plain, unit-tested Python.
- **One PostgreSQL database** for requests, audit log and (soon) vectors, so audit events are written in the same transaction as the change.
- **Full-text search first, hybrid later,** kept only if the evals say it's better.
- **Claude Opus 5.5 with structured outputs** *(v0.2)*, so the policy receives a validated object, not prose.

Reasons, trade-offs and what would change each one: [DECISIONS.md](DECISIONS.md).

## 7. Failure modes

| What can go wrong | How the system responds | Status |
|---|---|---|
| Invalid input (unknown channel, bad email) | Rejected with a 422 and a clear message | **Built** |
| Sender not found in the CRM | Request is accepted with no account; recorded in the audit log | **Built** |
| Proposed action the rules don't recognise, or missing an amount | Blocked: nothing runs | **Built** |
| High-value refund, Enterprise downgrade, data request | Routed to the named approver role | **Built** (decision); queue in v0.3 |
| Claude refuses or returns invalid output | Request handed to a human; event recorded | v0.2 |
| CRM or billing call times out | Retried with backoff, then handed to a human | v0.3 |
| Approval rejected | No action; agent sees the reason | v0.3 |

## 8. Evaluation

*Planned for v0.2.* A labelled set of ~40 fictional requests will measure classification accuracy (target 90%+), retrieval hit rate, action and routing correctness (target: zero high-risk actions without approval), cost and latency. See [evals/README.md](evals/README.md).

Today: 27 automated tests (risk rules, API, search, CRM lookup) run in CI on every push.

## 9. Deployment

### Run with Docker

```bash
cp .env.example .env
docker compose up --build
```

API docs: <http://localhost:8000/docs>. The API creates its tables and loads the fictional seed data on start.

### Try it

```bash
# A known customer reports a double charge
curl -s -X POST localhost:8000/requests -H 'content-type: application/json' -d '{
  "channel": "email",
  "customer_email": "accounts@harbourhvac.example",
  "subject": "Charged twice this month",
  "body": "We were charged twice for invoice INV-2291. Please refund one."
}'

# See what was recorded (use the id from the response above)
curl -s localhost:8000/requests/<id>/audit

# Find the relevant policy
curl -s "localhost:8000/knowledge/search?q=refund+charged+twice"

# Ask the policy what a $900 refund needs
curl -s -X POST localhost:8000/policy/evaluate -H 'content-type: application/json' \
  -d '{"action_type": "issue_refund", "account_plan": "growth", "amount_usd": "900"}'
```

### Run locally without Docker for the app

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and a Postgres you can reach (the `db` service from compose works: `docker compose up db`).

```bash
uv sync
export PYTHONPATH=backend:.
uv run python -m scripts.init_db
uv run uvicorn app.main:app --reload
```

### Run the tests

```bash
docker compose up -d db          # creates support_ops_test on first start
uv run pytest                     # uses TEST_DATABASE_URL, default points at that database
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

Hosted deployment (Render or Railway) is planned for v0.5.

## 10. Future improvements

- v0.2: Claude triage with structured outputs, eval set and report, Alembic migrations, hybrid retrieval.
- v0.3: approval queue with server-side role checks, action execution, timeouts and retries.
- v0.4: agent console and demo video.
- v0.5: hosted demo, metrics, evals in CI.

Known limitations today: the CRM is a mock, there is no authentication, and nothing calls an LLM yet.

## Repository layout

```
├── CUSTOMER_PROBLEM.md   who has the problem and what success looks like
├── ARCHITECTURE.md       design, components, lifecycle, data model
├── DECISIONS.md          choices and trade-offs
├── BUILD_PLAN.md         milestones v0.1 to v0.5
├── backend/app/          FastAPI app: routers, policy, integrations, services
├── data/seed/            fictional CRM records and knowledge articles
├── scripts/init_db.py    create tables and load seed data
├── tests/                unit and API tests
├── evals/                evaluation set and runner (v0.2)
├── docker/db/init.sql    enables pgvector, creates the test database
├── Dockerfile, docker-compose.yml
└── .github/workflows/ci.yml
```
