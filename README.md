# Support Operations Agent

An AI support operations system for a B2B SaaS support team. It receives a customer request, gathers context from the CRM and the knowledge base, has Claude propose an action and a reply, lets low-risk actions run, routes risky ones (large refunds, Enterprise downgrades, data requests) to the right person for approval, and records every step in an audit log.

**Live demo: [support-operations-agent.onrender.com](https://support-operations-agent.onrender.com)**. It runs on a free plan, so the first visit after a quiet spell can take about a minute to wake up.

> **Status: v0.4, connected to a real helpdesk.** New HubSpot tickets → CRM lookup → knowledge search → triage (Claude, or offline rules) → risk policy → execute, wait for approval, or hand to a human → an internal note with the draft reply back on the HubSpot ticket, plus a full audit trail, all visible in a small web console. Without HubSpot it runs on its own inbox, as the public demo does. 81 automated tests and a 12-case eval set. See [BUILD_PLAN.md](BUILD_PLAN.md).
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

Open the [live demo](https://support-operations-agent.onrender.com), or run the app yourself (section 9) and open <http://localhost:8000>.

The **guided demo** opens first. It has one tab for each of eight common support cases: a small refund, a large refund, a how-to question, a bug report, an admin lockout, an Enterprise downgrade, a GDPR deletion request and a legal threat. "Run this case" sends the request through the real pipeline, then you step through its eight stages (request received, customer lookup, help-article search, triage, risk policy, approval, tool action, outcome) with a plain-English note on what happened and why, read from that request's own audit log. Where an approval is needed, you approve it as the named role and watch the action run.

The **Console** tab shows:

- **Send a customer request**, with one-click samples for each route: a $49 refund that runs on its own, a $900 refund that waits for the billing lead, an Enterprise downgrade that waits for the CSM, a legal threat that goes straight to a human.
- **The queue**, filtered by status.
- **Each request's story**: the customer's account, what triage proposed and why, the evidence it used, the draft reply, and the full audit timeline.
- **Approvals**: switch "Acting as" to the named role to approve or reject. Any other role gets a clear refusal from the server.

A short demo video is planned.

### Connected to a real helpdesk

Set four settings and the agent works on real tickets in HubSpot's free Service Hub: every 10 minutes it pulls new tickets, runs each one through the same steps, and adds an internal note to the ticket with what it found, what it decided, and a draft reply. It never replies to the customer itself; a person sends the draft from HubSpot. Synced tickets appear in the console marked "HubSpot ticket". Setup takes about 15 minutes: [docs/HUBSPOT_SETUP.md](docs/HUBSPOT_SETUP.md).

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
uv run pytest                                    # 81 tests
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run python -m evals.run_evals                 # offline baseline
TRIAGE_MODE=claude uv run python -m evals.run_evals   # needs an API key; ~$0.30 for 12 cases
```

### Host the public demo (free)

The demo runs on two free plans: the app as a Docker web service on [Render](https://render.com/docs/free) and the database on [Neon](https://neon.com/docs/introduction/free-plan). Render's free database is deleted after 30 days, so it isn't used.

1. Create a Neon project and copy its connection string.
2. In Render, create a **Blueprint** from this repository; `render.yaml` describes the service. Paste the Neon connection string when Render asks for `DATABASE_URL`.
3. Open the service URL. Tables and seed data are created on start; `DEMO_MODE=true` adds a "Clear the demo" button. If `DATABASE_URL` is missing, the app stops at start-up with a message saying so.

Trade-offs: the free Render service sleeps after 15 minutes without traffic and takes about a minute to wake. The hosted demo uses the offline triager, so it costs nothing to run and needs no API key.

## 10. Future improvements

- Look customers up in HubSpot's contacts and companies instead of the demo CRM.
- A second helpdesk adapter (Zendesk or Freshdesk) behind the same `HelpdeskClient` interface.
- "Send reply" from the console once a person approves the draft.
- Handle a CRM outage the same way as a billing outage.
- Grow the eval set to 40 cases and run it against Claude; then try a cheaper model for triage.
- Hybrid retrieval (pgvector + full-text), kept only if the evals improve.
- Alembic migrations instead of creating tables on start.
- A short demo video.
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
│   ├── integrations/     helpdesk (HubSpot), CRM and billing clients
│   ├── services/         knowledge search, audit log, action executor
│   └── routers/          HTTP endpoints, including the approval queue
├── frontend/console/     the agent console: plain HTML, CSS and JavaScript, no build step
├── data/seed/            fictional CRM records and knowledge articles
├── evals/                eval cases, runner, latest reports
├── tests/                unit and API tests
├── docs/HUBSPOT_SETUP.md connect the agent to a free HubSpot account
├── scripts/              create tables and load seed data; run one helpdesk sync
├── Dockerfile, docker-compose.yml, docker/db/init.sql, render.yaml
└── .github/workflows/ci.yml
```
