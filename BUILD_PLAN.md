# Build Plan

Each milestone is a working, tested slice that ends with green CI and an updated README.

**"You build"** marks pieces worth writing yourself with Claude Code or Cursor as a pair: small, central to the story, and likely to come up in an interview. **"Pair build"** pieces can be mostly written by the assistant, as long as you read them and can explain them.

---

## v0.1 Foundations (done)

API, database, mock CRM, knowledge search, risk policy, audit log, tests, CI and Docker.

## v0.2 End-to-end flow (done)

| Piece | What it does, in plain words |
|---|---|
| `agent/schemas.py`: `TriageResult` | The exact shape triage must return: category, action, amount, evidence, draft reply. |
| `agent/prompts.py` | The instructions Claude gets, and how the request, account summary and articles are laid out. Versioned (`triage-v1`). |
| `agent/triage.py` | `ClaudeTriager` calls Claude with structured outputs and turns every failure into "go to a human". `OfflineTriager` does the same job with keyword rules. |
| `agent/orchestrator.py` | Runs the steps in order and writes an audit event for each. **The file to know best**: read it top to bottom until you can explain every line. |
| `integrations/billing.py` | A mock billing system that issues refunds. The idempotency key means the same request can never be refunded twice. |
| `services/executor.py` | Runs an allowed action; retries timeouts with growing waits; sends anything else to a human. |
| `routers/approvals.py` | The approval queue. Only the role the policy named can decide, and only once. |
| `evals/` | 12 labelled cases and a runner that scores the whole flow and fails on any unsafe action. |

I built the pieces that the first plan had marked "You build" (schema, prompt, orchestrator, approvals) so the flow works end to end now. Your pieces below build on top of it.

---

## Your exercises, in order

Each one is small, has a clear "done", and gives you something to say in an interview. Write the test first, watch it fail, then make it pass.

| # | Exercise | Done when | Time |
|---|---|---|---|
| 1 | **Past-due credit rule.** In `policy/risk.py`, credits (not refunds) on an account with status `past_due` always need the billing lead. Add `account_status` to `ProposedAction` and pass it from the orchestrator. | New unit test passes; all 81 old tests still pass | ~1 hour |
| 2 | **CRM outage.** If the CRM lookup raises an error, the request should go to a human, not return a 500. Copy how billing failures are handled. | A test with a CRM that raises shows status `needs_human` | ~1 hour |
| 3 | **20 new eval cases.** Write them in `evals/triage_cases.jsonl` from your own support experience, without reading `OfflineTriager`'s rules. Mixed requests, angry tone, vague amounts. | `run_evals` runs on 32 cases; you can explain each miss | ~2 hours |
| 4 | **Claude vs rules.** Run the evals with `TRIAGE_MODE=claude` and fill in the Claude column in the README. | Both columns filled, plus two sentences on what you learned | ~30 min, ~$1 |
| 5 | **Prompt v2.** Change one thing in the prompt, bump `TRIAGE_PROMPT_VERSION`, run the evals, keep it only if it's better. Record the result in DECISIONS.md. | A before/after table | ~1 hour |
| 6 | **Show why a request needs a human.** In the console, when a request's status is "Needs a human", show the reason from its `routed.human` audit event under the title. | You can see the reason for the legal-threat sample | ~1 hour |

---

## v0.3 Production readiness (pair build)

- Alembic migrations instead of `create_all`.
- Hybrid retrieval: embeddings in pgvector plus full-text, kept only if retrieval scores improve.
- Structured JSON logs and a small metrics endpoint: requests per hour, triage latency, cost per request, approval wait time.

## v0.4 Agent console and demo

| Piece | Who |
|---|---|
| Agent console: queue, request story, audit timeline, approve/reject (done) | Pair build |
| Hosted demo on Render + Neon (`render.yaml`, README section 9) (done) | Pair build |
| Guided demo: one tab per support case, stage by stage (done) | Pair build |
| A 3-minute demo video: one $49 refund that runs, one $900 refund that waits for the billing lead | **You build**: this is your interview story |

## v0.5 Real helpdesk

| Piece | Who |
|---|---|
| HubSpot ticket sync with internal-note write-back, scheduled every 10 minutes (done) | Pair build |
| Connect your free HubSpot account ([docs/HUBSPOT_SETUP.md](docs/HUBSPOT_SETUP.md)) | **You do**: about 15 minutes |
| Look customers up in HubSpot contacts instead of the demo CRM | Pair build |
| "Send reply" from the console after a person approves the draft | Pair build |

## v0.6 Shipping

| Piece | Who |
|---|---|
| Offline evals in CI, failing the build on any unsafe action | **You build** |
| Go through the roadmap's readiness scorecard and fix the gaps | **You build** |

---

## Working habits

- One branch per piece (`feat/past-due-credit-rule`), merged by pull request, even when you review your own. CI must pass before merging.
- Conventional commit messages: `feat: add past-due credit rule`, `test: cover CRM outage`, `docs: record prompt v2 result`.
- When you make a choice, add it to DECISIONS.md the same day.
- Before asking the assistant to write code, write the test (or at least its name and expected result) yourself. That keeps you in charge of what "correct" means.
