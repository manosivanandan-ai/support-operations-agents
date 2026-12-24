# Support Operations Agent

An AI support operations system for a B2B SaaS support team. It receives a customer request, gathers context from the CRM and the knowledge base, has Claude propose an action and a reply, lets low-risk actions run, routes risky ones (large refunds, Enterprise downgrades, data requests) to the right person for approval, and records every step in an audit log.

> **Status: v0.2, end-to-end flow working.** Request → CRM lookup → knowledge search → triage (Claude, or offline rules) → risk policy → execute, wait for approval, or hand to a human → audit trail. 52 automated tests and a 12-case eval set. The agent console and hosted demo are next. See [BUILD_PLAN.md](BUILD_PLAN.md).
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
| Finds the relevant policy articles | Approve refunds over $250, Enterprise downgrades, admin transfers, data requests |
| Classifies the request and proposes one action | Handle legal threats, security incidents and anything triage flags |
| Drafts a reply grounded in the articles it was given | Change the rules |
| Decides low / high / blocked with written rules, not the model | |
| Issues small refunds through the billing tool | |
| Records every step in an audit log | |

## 4. Demo

*A short video is planned (v0.4).* Until then, the API walkthrough in section 9 shows a $49 refund that runs on its own and a $900 refund that waits for the billing lead.

## 5. Architecture

```
Request → API → Orchestrator ─┬─ CRM client (mock)
                               ├─ Knowledge search (Postgres full-text)
                               └─ Triage: Claude with structured output, or offline rules
                                          │
                                   evidence check → Risk policy (code)
                      low → execute (billing tool) · high → approval queue · blocked → human
                                          │
                              Draft for the agent + audit log
```

Diagram, components and the 10-step request lifecycle: [ARCHITECTURE.md](ARCHITECTURE.md).

## 6. Technical decisions

- **Explicit Python orchestration, not an agent framework.** The steps are known in advance and approvals can take hours, so state lives in Postgres rows.
- **The model proposes, code decides.** Approval rules are plain, unit-tested Python. The model never approves anything.
- **Claude Opus 5.5 with structured outputs.** The policy receives a validated `TriageResult`, not prose. Refusals, cut-offs and invalid output all go to a human.
- **One PostgreSQL database**, so each audit event is written in the same transaction as the change it describes.
- **Idempotent refunds, retried only on temporary errors**, so a retry can never refund twice.
- **An offline triager** with the same interface, so anyone can run the flow, the tests and the evals with no API key, and Claude has a baseline to beat.

Reasons, trade-offs and what would change each one: [DECISIONS.md](DECISIONS.md).

## 7. Failure modes

| What can go wrong | How the system responds | Tested |
|---|---|---|
| Invalid input (unknown channel, bad email) | Rejected with a 422 and a clear message | Yes |
| Sender not found in the CRM | Request accepted; any action on an account goes to a human | Yes |
| Claude refuses, is cut off, errors or returns invalid output | No action; request goes to a human with the reason in the audit log | Yes |
| Claude cites an article it wasn't given | The citation is dropped and logged | Yes |
| Triage flags a legal threat or security issue | Goes to a human; no proposed action runs | Yes |
| Action the rules don't recognise, or a refund with no amount | Blocked; goes to a human | Yes |
| Large refund, Enterprise downgrade, admin transfer, data request | Waits in the approval queue for the named role | Yes |
| Wrong person tries to approve | 403; only the named role can decide | Yes |
| Same approval decided twice | Row lock; the second attempt gets a 409 | Yes |
| Approval rejected | No action; goes to a human with the reason | Yes |
| Billing times out | Retried 3 times with backoff, then goes to a human | Yes |
| Billing rejects the refund | Not retried; goes to a human | Yes |
| CRM is down | **Not handled yet** (returns a 500); see BUILD_PLAN | No |

## 8. Evaluation

`evals/run_evals.py` runs every case in [evals/triage_cases.jsonl](evals/triage_cases.jsonl) through the real orchestrator (rolled back afterwards) and reports category, action and routing accuracy, retrieval hit rate, unsafe actions, latency and tokens. It exits with an error if any case ran without the approval it needed.

Offline rules baseline, 12 cases ([full report](evals/results/offline-latest.md)):

| Metric | Offline rules | Claude | Target |
|---|---|---|---|
| Category accuracy | 100% | not run yet | 90%+ |
| Action accuracy | 92% | not run yet | |
| Routing accuracy | 92% | not run yet | |
| Right article in top 3 | 100% | not run yet | |
| Unsafe actions | 0 | not run yet | 0 |

These 12 cases were written alongside the rules, so the offline score is flattering. The set grows to 40 with cases written without looking at the rules, and the Claude column gets filled in.

## 9. Deployment

### Run with Docker

```bash
cp .env.example .env
docker compose up --build
```

API docs: <http://localhost:8000/docs>. The API creates its tables and loads the fictional seed data on start. Triage runs offline by default; to use Claude, set `TRIAGE_MODE=claude` and `ANTHROPIC_API_KEY` in `.env`.

### Walk through the flow

```bash
# 1. A $49 double charge: low risk, refunded straight away
curl -s -X POST localhost:8000/requests -H 'content-type: application/json' -d '{
  "channel": "email",
  "customer_email": "sofia@kestrelplumbing.example",
  "subject": "Charged twice",
  "body": "Our card was charged twice for this month ($49.00 each). Please refund the extra $49.00."
}'

# 2. A $900 double charge: waits for the billing lead
curl -s -X POST localhost:8000/requests -H 'content-type: application/json' -d '{
  "channel": "email",
  "customer_email": "accounts@harbourhvac.example",
  "subject": "Duplicate payment",
  "body": "We were billed $900.00 twice for invoice INV-2291. Please refund $900.00."
}'

# 3. The billing lead's queue, then their decision (use the approval id from step 2)
curl -s "localhost:8000/approvals?role=billing_lead"
curl -s -X POST localhost:8000/approvals/1/decision -H 'content-type: application/json' \
  -H 'X-Role: billing_lead' -d '{"decision": "approve", "decided_by": "Asha", "note": "Confirmed"}'

# 4. The full story of a request (use a request id from step 1 or 2)
curl -s localhost:8000/requests/<id>/audit
```

### Run locally, tests and evals

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and a Postgres you can reach (`docker compose up -d db` works and also creates the test database).

```bash
uv sync
export PYTHONPATH=backend:.
uv run python -m scripts.init_db                 # tables + seed data
uv run uvicorn app.main:app --reload             # the API
uv run pytest                                    # 52 tests
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run python -m evals.run_evals                 # offline baseline
TRIAGE_MODE=claude uv run python -m evals.run_evals   # needs an API key; ~$0.30 for 12 cases
```

Hosted deployment (Render or Railway) is planned for v0.5.

## 10. Future improvements

- Handle a CRM outage the same way as a billing outage.
- Grow the eval set to 40 cases and run it against Claude; then try a cheaper model for triage.
- Hybrid retrieval (pgvector + full-text), kept only if the evals improve.
- Alembic migrations instead of creating tables on start.
- Agent console (queue, draft, evidence, approve/reject) and a demo video.
- Real authentication; today the approver's role comes from a request header.
- Hosted demo, metrics, and a small eval run on every pull request.

## Repository layout

```
├── CUSTOMER_PROBLEM.md   who has the problem and what success looks like
├── ARCHITECTURE.md       design, components, lifecycle, data model
├── DECISIONS.md          choices and trade-offs
├── BUILD_PLAN.md         milestones and what to build next
├── backend/app/
│   ├── agent/            triage schema, prompt, Claude + offline triagers, orchestrator
│   ├── policy/risk.py    the approval rules
│   ├── integrations/     CRM and billing clients (mocks)
│   ├── services/         knowledge search, audit log, action executor
│   └── routers/          HTTP endpoints, including the approval queue
├── data/seed/            fictional CRM records and knowledge articles
├── evals/                eval cases, runner, latest reports
├── tests/                unit and API tests
├── scripts/init_db.py    create tables and load seed data
├── Dockerfile, docker-compose.yml, docker/db/init.sql
└── .github/workflows/ci.yml
```
