# Build Plan

Five milestones, each a working, tested slice. Every milestone ends with green CI and a short entry in the README.

For each piece, **"You build"** means it is a good piece to write yourself with Claude Code or Cursor as a pair: small, central to the story, and something an interviewer is likely to ask you to explain or change live. **"Pair build"** means it's fine to let the assistant write most of it, as long as you read it and can explain it.

---

## v0.1 Foundations (done)

The engineering base: an API, a database, tests and CI. This replaces the separate "weeks 1–2" practice project.

| Piece | What it does, in plain words | Who |
|---|---|---|
| `models.py` | Describes the database tables in Python. SQLAlchemy turns each class into a table. | Read and explain |
| `routers/requests.py` | The `POST /requests` endpoint: checks the input, saves the request, looks up the customer, writes two audit events. | Read and explain |
| `policy/risk.py` | The rules that decide what needs approval. Plain `if`/`match` logic, no AI. | Read closely: this is the heart of the story |
| `services/knowledge.py` | Searches the help articles using Postgres's built-in text search. | Read and explain |
| `tests/` | 27 tests: rule tests with no database, and API tests against a real Postgres. | Run them, break one on purpose, fix it |
| CI, Docker, compose | Runs lint, type checks and tests on every push; packages the app as a container. | Pair build |

**Your first exercises (about an hour each):**
1. Add a rule: credits (not refunds) on accounts with status `past_due` always need the billing lead. Write the test first, watch it fail, then change `risk.py`.
2. Add a `GET /requests?status=received` endpoint that lists requests, newest first, with a test.
3. Add two knowledge articles and a search test that proves each is found.

---

## v0.2 Triage with Claude, plus the first evals

| Piece | What it does | Who |
|---|---|---|
| `agent/schemas.py`: `TriageResult` | The exact shape Claude must return: category, confidence, proposed action, amount, evidence slugs, draft reply. | **You build** |
| `agent/prompts.py` | The system prompt and how the request, account summary and evidence are laid out. Versioned (`TRIAGE_PROMPT_V1`). | **You build**: this is product thinking in code |
| `agent/triage.py` | Calls Claude with `messages.parse()`, handles refusals and errors, records tokens and latency. | Pair build |
| `agent/orchestrator.py` | Runs identify → retrieve → triage → policy for a request and writes an audit event per step. | **You build** (it's a sequence of function calls) |
| `evals/triage_cases.jsonl` | ~40 realistic fictional requests with the correct answer for each. | **You build**: your support domain knowledge shows here |
| `evals/run_evals.py` | Scores accuracy, retrieval hit rate, routing correctness, cost and latency. | Pair build |
| Alembic migrations | Replace `create_all` with versioned schema changes. | Pair build |
| Vector search | Embeddings in pgvector, combined with full-text. Keep it only if the eval numbers improve. | Pair build, you run the comparison |

**Done when** `POST /requests` returns a validated triage result, the eval report shows accuracy and cost, and the README has the first numbers.

---

## v0.3 Approvals, actions and failure handling

| Piece | What it does | Who |
|---|---|---|
| `approvals` table and endpoints | Pending approvals; `POST /approvals/{id}/approve` and `/reject` with a reason. | **You build** |
| Role check | Only the role the policy named can approve (a simple header-based role in the demo). Enforced on the server. | **You build** |
| Action executor | Carries out low-risk or approved actions through the mock CRM and a mock billing service. | Pair build |
| Timeouts and retries | A slow or failing integration is retried a few times, then handed to a human with the error recorded. | Pair build; you write the tests that simulate failure |
| Failure-mode tests | CRM down, Claude refuses, Claude returns an action the policy blocks, approval rejected. | **You build** |

**Done when** the roadmap's definition of done holds: a realistic request is retrieved, a tool is called, an action is proposed, approval is requested when needed, and the audit trail explains it all.

---

## v0.4 Agent console and demo

| Piece | What it does | Who |
|---|---|---|
| Small web UI (React or plain HTML) | A queue of requests; for each one, the draft, the evidence, the proposed action and the approve/reject buttons. | Pair build (Lovable or Cursor is fine here) |
| Audit timeline view | Shows each step of a request in order. | Pair build |
| Demo script and GIF | A 3-minute walkthrough: one low-risk request, one $900 refund that waits for the billing lead. | **You build**: this is your interview story |

---

## v0.5 Production readiness

| Piece | What it does | Who |
|---|---|---|
| Deploy to Render or Railway | Public demo URL, managed Postgres, secrets in the platform. | Pair build |
| Structured logs and a metrics endpoint | Requests per hour, triage latency, cost per request, approval wait time. | Pair build |
| Evals in CI | A small eval subset runs on every pull request and fails the build if accuracy drops. | **You build** |
| Readiness scorecard | Go through the roadmap's checklist and fix the gaps. | **You build** |

---

## Working habits for every milestone

- One branch per piece (`feat/approval-endpoints`), merged by pull request, even when you are the only reviewer. CI must pass before merge.
- Conventional commit messages: `feat: add approval endpoints`, `test: cover CRM timeout`, `docs: record retrieval decision`.
- When you make a choice, add it to DECISIONS.md the same day while the reason is fresh.
- Before asking the assistant to write code, write the test (or at least the test's name and expected result) yourself. It keeps you in charge of what "correct" means.
