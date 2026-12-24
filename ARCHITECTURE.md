# Architecture

This document describes the target design and marks what exists today. Status legend:
**Built** (in the code now) and **Planned** (with the milestone from [BUILD_PLAN.md](BUILD_PLAN.md)).

## System diagram

```mermaid
flowchart TD
    IN["Incoming request<br/>email · chat · CRM case"] --> API["FastAPI<br/>POST /requests"]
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
| CRM client | One interface (`CRMClient`) with two methods; mock implementation reads seeded Postgres tables | `backend/app/integrations/crm.py` | **Built** (mock) |
| Knowledge search | Postgres full-text search with ranking and highlighted snippets; falls back to "any word" matching for long messages | `backend/app/services/knowledge.py` | **Built** |
| Vector search | Embeddings stored in pgvector, combined with full-text ("hybrid") | same module | Planned v0.2 |
| Risk policy | Decides low / high / blocked and the approver role for any proposed action | `backend/app/policy/risk.py` | **Built** |
| Audit log | Append-only events, written in the same transaction as the change they describe | `backend/app/services/audit.py` | **Built** |
| Orchestrator | Runs the steps for a request in a fixed order and records each one | `backend/app/agent/` | Planned v0.2 |
| LLM triage | Claude returns category, proposed action and draft reply as validated JSON | `backend/app/agent/` | Planned v0.2 |
| Approval queue | Pending approvals, approve/reject endpoints, role checks | `backend/app/routers/approvals.py` | Planned v0.3 |
| Action executor | Calls the integration to carry out an approved or low-risk action, with timeout and retry | `backend/app/integrations/` | Planned v0.3 |
| Agent console | Small web UI: queue, draft, evidence, approve/reject | `frontend/` | Planned v0.4 |
| Evals | Labelled cases and a runner that scores triage, retrieval and routing | `evals/` | Planned v0.2 |

`integrations/` lives inside `backend/app/` rather than at the repo root so it can be imported as part of the app package.

## Request lifecycle (target)

1. **Receive** (*Built*). `POST /requests` validates the payload and stores it. Audit: `request.received`.
2. **Identify the customer** (*Built*). Look up the sender's email in the CRM and link the account. Audit: `crm.lookup`.
3. **Retrieve evidence** (*Built as an endpoint, wired into the flow in v0.2*). Search the knowledge base with the request text; keep the top articles and their scores. Audit: `kb.search`.
4. **Triage with Claude** (v0.2). Send the request, the account summary (plan, status, region; no contact details) and the evidence. Claude returns a validated object: category, confidence, proposed action, amount if any, the article slugs it relied on, and a draft reply. Audit: `llm.triage` with model, tokens, latency and prompt version.
5. **Apply the risk policy** (*Built as a module, wired in v0.2*). The proposed action goes to `policy.evaluate`. Audit: `policy.decision`.
6. **Route** (v0.3). Low risk: execute. High risk: create a pending approval for the named role. Blocked: hand to a human with the reason.
7. **Approve or reject** (v0.3). A person with the right role decides. Audit: `approval.decided` with who and why.
8. **Execute** (v0.3). Call the integration with a timeout and retries; record the result or the error. Audit: `action.executed` or `action.failed`.
9. **Hand back** (v0.3). The agent sees the draft, the evidence and the trail, edits if needed, and sends from the helpdesk.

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

Planned tables: `kb_chunks` with an `embedding vector(...)` column (v0.2), `triage_results` (v0.2), `approvals` (v0.3).

## Boundaries that matter

- **AI proposes, code decides.** Claude never decides whether an action is allowed. The risk policy is plain, unit-tested Python, and the approval queue is enforced on the server.
- **Integrations behind interfaces.** The orchestrator only knows `CRMClient`, never a vendor SDK. Swapping the mock for a real CRM is one new class.
- **The audit log is written with the change.** Each event is added in the same database transaction as the change it describes, so a crash can't leave an action without its record, or a record without its action.
- **Minimum data to the model.** Besides the text the customer wrote, the model gets only the account's plan, status and region from the CRM, not contact names, emails or payment details.

## Running it

See [README.md](README.md#9-deployment). Local: `docker compose up --build`, then open `http://localhost:8000/docs`.
