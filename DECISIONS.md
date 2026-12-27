# Technical Decisions

Each decision records the choice, the options considered, why, what it costs, and what would make us revisit it. 

---

## 1. Orchestration: explicit Python steps, not an agent framework

**Choice.** The orchestrator is ordinary Python: a fixed sequence of steps (identify customer, retrieve, triage with Claude, apply policy, route) with each step's result saved to the database. Claude is called through the official Anthropic SDK.

**Considered.** LangGraph; OpenAI Agents SDK; a fully autonomous tool-calling loop where the model decides which tools to call and when.

**Why.**
- The workflow is known in advance. Support triage always needs the same context in the same order, so letting a model choose the order adds cost and unpredictability without adding value.
- Approvals can take hours. A request has to stop, wait for a person, and resume later, possibly after a restart. Keeping state in Postgres rows (`status`, `approvals`) makes that straightforward and inspectable with plain SQL.
- Every step is easy to test and to explain in a review. There is no framework behaviour to look up.

**Cost.** We write our own state handling and retries, and lose a framework's built-in tracing and graph visualisation.

**Revisit when** the flow needs branches the model should choose at run time (for example, multi-step investigations across several systems). LangGraph's checkpointing would then earn its place.

---

## 2. Model: Claude Opus 5.5 with structured outputs

**Choice.** `claude-opus-5-5` for triage and drafting, called with `client.messages.parse()` and a Pydantic model so the response is validated against a schema before the code uses it.

**Why.**
- **Structured outputs.** The policy layer needs a typed object (`category`, `proposed_action`, `amount_usd`, `evidence_slugs`, `draft_reply`), not prose to parse. With schema-constrained output, a malformed response is an error we can catch, not a silent bug.
- **Quality where it matters.** Drafts go to real customers and must follow policy articles exactly. Start with a strong model, measure, then try cheaper ones.
- **Cost is visible.** Opus 5.5 is priced at $4 per million input tokens and $20 per million output tokens. A triage call is roughly 3,000 tokens in and 500 out, about $0.02 per request, or ~$35 a week at Fieldlight's volume (thinking tokens add to this; the audit log will show the real figure). Every call's tokens and latency go in the audit log.

**Details to get right.**
- Opus 5.5's default effort is `medium`. Set effort explicitly per call: `low` for classification, `medium` for drafting, measured on the eval set.
- Opus 5.5 does not accept forced tool choice, so the design relies on structured outputs rather than forcing a tool call.
- Check `stop_reason` before reading the result. A `refusal` stop is handled as "hand to a human", and the server-side refusal fallback is enabled.
- The prompt and schema carry a version number, recorded with every result, so a change in behaviour can be traced to a prompt change.

**Revisit when** the eval set exists: compare Claude Haiku 5.5 or Sonnet 5.5 for the classification step. If accuracy stays above 90%, the cheaper model wins for that step.

---

## 3. Database: PostgreSQL with pgvector

**Choice.** One PostgreSQL database holds requests, the audit log, mock CRM data, knowledge articles and (next) embeddings via the pgvector extension.

**Considered.** Postgres plus a separate vector database (Qdrant, Pinecone); SQLite for simplicity.

**Why.**
- At this scale (hundreds of articles, thousands of requests a week) one database is enough. One service to run, back up and secure.
- Audit events and the changes they describe are written in **one transaction** (see decision 6). That guarantee is only easy when both live in the same database.
- Postgres gives full-text search, JSONB for flexible audit payloads, and vector search in one place.
- SQLite was rejected because the app relies on Postgres features, and tests should run on the same database as production.

**Revisit when** vector search needs exceed what pgvector handles comfortably (millions of chunks, heavy filtering), or retrieval needs a dedicated team.

---

## 4. Retrieval: full-text first, then hybrid, decided by evals

**Choice.** Start with Postgres full-text search (ranked, with highlighted snippets, and an "any word" fallback for long customer messages). Next, add embeddings in pgvector and combine both rankings ("hybrid search").

**Why start with full-text.**
- Support questions share vocabulary with policy articles ("refund", "SSO", "invoice"), so keyword search is a strong baseline.
- It needs no extra service or API key, and gives a number to beat. Adding embeddings without a baseline would mean claiming an improvement we never measured.

**Open question.** Anthropic does not provide an embeddings model. Options: Voyage AI (hosted, the provider Anthropic's docs point to) or a local open-source model such as `bge-small` (free, runs in the container, slightly lower quality). Decide on the eval set's retrieval hit rate and on whether article text may leave our infrastructure.

---

## 5. Risk and approvals: AI proposes, code decides

**Choice.** The model only *proposes* an action. A plain Python function, `policy.risk.evaluate`, decides whether it is low risk, high risk (and which role approves), or blocked. Rules live in one file with unit tests.

| Action | Rule |
|---|---|
| Internal note | Low risk |
| Customer reply | Agent review while in pilot mode; automatic afterwards |
| Refund or credit | Up to $250: low. Above $250: billing lead. Above $5,000: finance manager. No positive amount: blocked |
| Plan change | Enterprise downgrade: CSM. Other changes: low. Same or unknown plan: blocked |
| Admin transfer | Tier-2 specialist (security-sensitive) |
| Data export or deletion | Compliance (GDPR) |
| Anything else | Blocked |

**Why.**
- A rule like "refunds above $250 need the billing lead" must hold every time. A model will follow it most of the time, which is not good enough for money or personal data.
- Rules in code can be reviewed by the billing lead, tested in milliseconds, and changed with a pull request that shows exactly what changed.
- The safe default is to block: anything the rules don't recognise does nothing.

**Cost.** New action types need a code change, and the rules can't weigh soft signals such as an angry tone. That judgement stays with people.

---

## 6. Audit log: append-only, written with the change

**Choice.** Every step writes an `audit_events` row: event type, actor (`system`, `agent:<name>`, `llm:<model>`), JSON payload and time. Rows are only inserted, never updated or deleted. Events are added in the same transaction as the change they describe.

**Why.** Compliance must be able to answer "what happened to this request, and who decided?" CUSTOMER_PROBLEM.md sets a target of 100% of actions with a complete trace. Writing in one transaction means a crash can never leave an action without its record.

**Revisit when** volume grows large enough to need a separate log store, or when tamper-evidence is required (for example, hash-chaining each event to the previous one).

---

## 7. Integrations behind interfaces

**Choice.** The app talks to the CRM only through `CRMClient`, a small interface with two methods. Today `MockCRM` reads seeded Postgres tables. Billing will follow the same pattern.

**Why.** It keeps vendor details out of the business logic, makes tests fast and deterministic, and shows how the system would plug into a customer's real CRM during a deployment: write one adapter, keep everything else.

The billing tool follows the same pattern (`BillingClient`, `MockBilling`). A real adapter adds a network timeout; retries and the hand-off to a human already exist (decision 9).

---

## 8. An offline triager beside Claude

**Choice.** `OfflineTriager` applies keyword rules and returns the same `TriageResult` shape as Claude. It is the default (`TRIAGE_MODE=offline`).

**Why.** Anyone can clone the repo and run the full flow, tests and evals with no API key or cost. It also gives the eval report a baseline, so the case for Claude rests on measured gains on cases the rules get wrong (unclear amounts, mixed requests, tone), not on assumption.

**Caveat.** The first 12 eval cases were written alongside the rules, so the offline score on them is flattering. New cases must be written without looking at the rules.

---

## 9. Refunds are idempotent and retried only for temporary errors

**Choice.** Every refund call carries an idempotency key (`<request id>:<action>`). The executor retries only `TransientIntegrationError` (timeouts, 503s), three tries with 0.5s and 1s waits; any other error goes straight to a human.

**Why.** A retry after a timeout must never refund twice: the request may have succeeded and only the reply was lost. Retrying a permanent error (bad account, rejected amount) wastes time and hides the real problem.

---

## 10. Console in plain HTML and JavaScript, served by the API

**Choice.** The agent console is three static files (`index.html`, `styles.css`, `app.js`) that FastAPI serves at `/console`. No React, no build step.

**Why.** The console exists to show the workflow, not to be a product UI. One container runs everything, so the demo deploys as a single free service. All text from the API goes in with `textContent`, so a customer's message can never inject HTML.

**Revisit when** the console needs real state handling (many screens, live updates, sign-in). Then React or Next.js, as the roadmap suggests.

---

## 11. Hosting: Render's free web service plus Neon's free Postgres

**Choice.** The public demo runs the Docker image on Render's free plan, with the database on Neon's free plan.

**Considered.** Render's own free Postgres (deleted after 30 days); Railway (app and database in one place, $5 of free usage a month, apps sleep when idle); Fly.io (pay as you go).

**Why.** Both free plans have no end date, so a recruiter can open the demo months from now. The image is the same one CI builds.

**Cost.** The free Render service sleeps after 15 minutes idle and takes about a minute to wake, which is fine for a portfolio link and would not be for real users.

---

## 12. Smaller engineering choices

| Choice | Reason |
|---|---|
| FastAPI with synchronous SQLAlchemy | Input validation and API docs for free; sync code is easier to read and debug at this volume. |
| Pydantic schemas for every input and output | Bad input gets a clear 422 error before it reaches the database. |
| Tests run on real Postgres, each test rolled back | Tests exercise the same features production uses; rollback keeps tests independent. |
| Tables created from models for now; Alembic migrations next |
| Hosted `postgres://` URLs rewritten to `postgresql+psycopg://` in settings | Neon, Render and Railway all hand out the short form; the app accepts it as is. | Fast start now, versioned schema changes before the schema starts changing often. |
| `uv` for dependencies, with a lockfile | Reproducible installs locally, in CI and in Docker. |
| Ruff for lint and format, mypy in strict mode | One fast tool for style; types catch mistakes in a codebase that will grow. |
| Settings from environment variables, `.env.example` committed | No secrets in the repo; the same image runs in every environment. |
| Fictional data only, on `.example` domains | No real customer or employer data in a public repository. |

---

## 13. Real helpdesk: HubSpot's free Service Hub, polled, writing internal notes

**Choice.** The agent pulls new tickets from HubSpot through its CRM API every 10 minutes and writes its result back as an internal note on each ticket. It never replies to the customer itself. HubSpot sits behind a `HelpdeskClient` interface with two methods, like the CRM and billing clients.

**Considered.** Zendesk and Freshdesk (14-day trials, then paid), Jira Service Management (7-day trial), Zoho Desk (free with an API, set aside by choice), Zammad (free and open source, but needs its own server) and FreeScout (open source; its API add-on is paid). HubSpot is the only well-known helpdesk that stays free with API access.

**Why polling.** Free HubSpot accounts and service keys don't offer webhooks for this, and the free Render service sleeps when idle. A GitHub Actions schedule calls `POST /helpdesk/sync` every 10 minutes, which also wakes the app. The endpoint needs a secret token, so visitors to the public demo can't trigger it.

**Why notes, not replies.** During the pilot a person reads every reply before it goes out (decision 5). A note keeps the agent's work where the support team already works, and the send stays a human act.

**Safety.** Each ticket has a unique link row, so a ticket is never processed twice, even if two syncs overlap. Each ticket is committed on its own, so one bad ticket doesn't block the rest. Rate limits and server errors are retried with growing waits; a bad key or missing scope fails at once with HubSpot's own message. Ticket text is escaped before it goes into the note.

**Cost.** Up to 10 minutes' delay before a ticket is picked up. Customers who aren't in the demo CRM can be answered but not refunded automatically; looking them up in HubSpot is the next step.
