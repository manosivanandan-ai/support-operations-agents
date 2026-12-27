# Architecture

This document describes the target design and marks what exists today. Status legend:
**Built** (in the code now) and **Planned** (with the milestone from [BUILD_PLAN.md](BUILD_PLAN.md)).

## System diagram

```mermaid
flowchart TD
    IN["Incoming request<br/>email · chat · CRM case"] --> API["FastAPI<br/>POST /requests"]
    HS["HubSpot tickets<br/>polled every 10 min"] --> SYNC["Helpdesk sync<br/>POST /helpdesk/sync"]
    SYNC --> ORCH
    OUT -.internal note.-> HS
    API --> ORCH["Orchestrator<br/>(explicit steps, Python)"]

    subgraph CONTEXT["Gather context"]
        KB["Knowledge search<br/>Postgres full-text → + pgvector"]
        CRM["CRM client<br/>mock today, real API later"]
    end

    ORCH --> KB
    ORCH --> CRM
    ORCH --> LLM["Claude<br/>classify · propose action · draft reply<br/>(structured output)"]
    LLM --> POLICY["Risk policy<br/>plain Python rules"]

    POLICY -->|low risk| EXEC["Execute action<br/>through integration"]
    POLICY -->|high risk| APPROVAL["Approval queue<br/>billing lead · CSM · compliance"]
    POLICY -->|blocked| HUMAN["Hand to a human<br/>no action taken"]
    APPROVAL -->|approved| EXEC
    APPROVAL -->|rejected| HUMAN

    EXEC --> OUT["Draft reply for agent review"]
    HUMAN --> OUT

    ORCH -.every step.-> AUDIT[("Audit log<br/>append-only")]
    POLICY -.-> AUDIT
    APPROVAL -.-> AUDIT
    EXEC -.-> AUDIT
```

The same flow in plain text, for readers without Mermaid:

```
Incoming request → API → Orchestrator ─┬─ Knowledge search
                                        ├─ CRM lookup
                                        └─ Claude: category, proposed action, draft
                                                   │
                                              Risk policy (code)
                                  ┌───────────────┼───────────────┐
                               low risk        high risk        blocked
                                  │                │               │
                               execute    approval queue → execute  human
                                  └──────── draft reply + audit log ┘
```

## Components

| Component | Responsibility | Where | Status |
|---|---|---|---|
| HTTP API | Validates input, exposes requests, audit trail, search, CRM lookup and policy check | `backend/app/routers/` | **Built** |
| Request store | Saves each request with channel, sender and linked account | `models.SupportRequest` | **Built** |
| Helpdesk sync | Pulls new HubSpot tickets, runs each through the orchestrator once (unique link per ticket), writes an internal note back | `backend/app/services/helpdesk_sync.py`, `backend/app/integrations/hubspot.py` | **Built** |
| CRM client | One interface (`CRMClient`) with two methods; mock implementation reads seeded Postgres tables | `backend/app/integrations/crm.py` | **Built** (mock) |
| Knowledge search | Postgres full-text search with ranking and highlighted snippets; falls back to "any word" matching for long messages | `backend/app/services/knowledge.py` | **Built** |
| Vector search | Embeddings stored in pgvector, combined with full-text ("hybrid") | same module | Planned |
| Risk policy | Decides low / high / blocked and the approver role for any proposed action | `backend/app/policy/risk.py` | **Built** |
| Audit log | Append-only events, written in the same transaction as the change they describe | `backend/app/services/audit.py` | **Built** |
| Orchestrator | Runs the steps for a request in a fixed order and records each one | `backend/app/agent/orchestrator.py` | **Built** |
| Triage | Claude returns category, proposed action and draft reply as validated JSON; offline keyword rules do the same with no API key | `backend/app/agent/triage.py` | **Built** |
| Approval queue | Pending approvals, approve/reject endpoint, server-side role check, row lock so a decision happens once | `backend/app/routers/approvals.py` | **Built** (demo auth via header) |
| Billing tool | Mock billing system that issues refunds, with idempotency keys and failure injection | `backend/app/integrations/billing.py` | **Built** (mock) |
| Action executor | Carries out an allowed action; retries temporary errors with backoff, hands permanent ones to a human | `backend/app/services/executor.py` | **Built** |
| Agent console | Queue, request story (account, triage, evidence, draft, audit timeline), approve/reject; plain HTML and JavaScript served by the API at `/console` | `frontend/console/` | **Built** |
| Guided demo | One tab per common case; runs it for real, then explains each of the 8 stages from the request's audit log | `frontend/console/tour.js` | **Built** |
| Evals | Labelled cases and a runner that scores triage, retrieval, routing and unsafe actions | `evals/` | **Built** (12 cases) |

`integrations/` lives inside `backend/app/` rather than at the repo root so it can be imported as part of the app package.

## Request lifecycle (target)

All steps below are **Built**; `backend/app/agent/orchestrator.py` runs them in this order.

1. **Receive.** `POST /requests` validates the payload and stores it. Audit: `request.received`.
2. **Identify the customer.** Look up the sender's email in the CRM and link the account. Audit: `crm.lookup`.
3. **Retrieve evidence.** Search the knowledge base with the request text; keep the top 3 articles and their scores. Audit: `kb.search`.
4. **Triage.** Send the request, the account summary (plan, status, region; no contact details) and the evidence. The triager returns a validated object: category, confidence, proposed action, amount if any, the article slugs it relied on, whether a human is needed, and a draft reply. Audit: `triage.completed` (or `triage.failed`) with model, tokens, latency and prompt version.
5. **Check the evidence.** Any article slug the model cites that wasn't retrieved is dropped. Audit: `triage.unknown_evidence`.
6. **Apply the risk policy.** The proposed action goes to `policy.evaluate`. Audit: `policy.decision`.
7. **Route.** Low risk: execute. High risk: create a pending approval for the named role (`approval.requested`). Blocked, triage failed, a human asked for, or an account action with no account found: hand to a human (`routed.human`).
8. **Approve or reject.** A person with the right role decides through `POST /approvals/{id}/decision`. Audit: `approval.decided` with who and why.
9. **Execute.** Call the integration with retries for temporary errors and an idempotency key so a retry never refunds twice. Audit: `action.executed`, `action.no_change` (reply only), `action.handoff` (prepared for an agent) or `action.failed`.
10. **Hand back.** Status `ready_for_agent`: the agent sees the draft, the evidence and the trail, edits if needed, and sends from the helpdesk.

## Data model

```
crm_accounts (mock CRM)           kb_articles
  id, name, plan, mrr_usd,          id, slug, title, category, body
  csm_name, region, status          GIN full-text index on title + body
      ▲
      │                           support_requests
crm_contacts (mock CRM)             id (uuid), channel, customer_email,
  account_id → crm_accounts          subject, body, status,
  name, email (unique), role         account_id → crm_accounts, created_at
                                          ▲
                                    audit_events (append-only)
                                      id, request_id → support_requests,
                                      event_type, actor, payload (JSONB), created_at
```

Also built: `triage_results` (one per request: triager, model, prompt version, result, tokens, latency), `approvals` (action, approver role, status, who decided and when) and `billing_refunds` (the mock billing system, unique idempotency key).

Planned: `kb_chunks` with an `embedding vector(...)` column for hybrid search.

## Boundaries that matter

- **AI proposes, code decides.** Claude never decides whether an action is allowed. The risk policy is plain, unit-tested Python, and the approval queue is enforced on the server.
- **Integrations behind interfaces.** The orchestrator only knows `CRMClient`, never a vendor SDK. Swapping the mock for a real CRM is one new class.
- **The audit log is written with the change.** Each event is added in the same database transaction as the change it describes, so a crash can't leave an action without its record, or a record without its action.
- **Minimum data to the model.** Besides the text the customer wrote, the model gets only the account's plan, status and region from the CRM, not contact names, emails or payment details.

## Running it

See [README.md](README.md#9-deployment). Local: `docker compose up --build`, then open `http://localhost:8000/docs`.
