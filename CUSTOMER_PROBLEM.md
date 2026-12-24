# Customer Problem

> **Fictional scenario.** Fieldlight and every person, account and number below are invented for this portfolio project. They are modelled on patterns common to B2B SaaS support teams, not on any real company or customer.

## Customer

**Fieldlight** is a B2B SaaS company that sells scheduling and dispatch software to field-service businesses (HVAC, plumbing, electrical contractors).

| Fact | Value |
|---|---|
| Business customers | ~2,400 accounts across three plans: Starter, Growth, Enterprise |
| Support team | 12 tier-1 agents, 2 tier-2 specialists, 1 billing lead |
| Request volume | ~1,600 requests per week |
| Channels | Email (60%), in-app chat (30%), cases logged in the CRM by account managers (10%) |
| Systems | A helpdesk for tickets, a CRM for accounts and plans, a billing system, an internal knowledge base of ~300 articles |

## Who feels the pain

- **Tier-1 agents** answer most requests. They switch between four tools for every ticket.
- **The billing lead** approves refunds and credits, often from a Slack message with no context.
- **Customer success managers (CSMs)** own Enterprise accounts and find out about plan changes after the fact.
- **Finance and compliance** need to know who approved what, and why.

## Current workflow

For a typical request ("We were charged twice this month, please refund one"):

1. Agent reads the email and guesses the category (billing, access, how-to, bug, data request).
2. Agent searches the knowledge base for the right policy. *(~4 min)*
3. Agent opens the CRM to find the account, plan, contract value and CSM. *(~3 min)*
4. Agent checks the billing system to confirm the double charge. *(~3 min)*
5. Agent decides whether they are allowed to act. Refunds above $250 need the billing lead, so the agent pings them in chat and waits. *(minutes to a day)*
6. Agent performs the action in the billing system or CRM.
7. Agent writes a reply, often rewriting the same explanation they wrote yesterday. *(~5 min)*
8. Agent leaves a short internal note, if they remember.

## Where it hurts

| Pain | Evidence |
|---|---|
| Slow first response | Median first response on email is ~9 hours; chat customers wait ~25 minutes for anything beyond a greeting. |
| Time lost to lookup | Agents estimate ~40% of handle time goes to searching docs and the CRM, not helping the customer. |
| Inconsistent decisions | Two agents given the same refund request often answer differently because the policy is spread across three articles. |
| Weak audit trail | Last quarter finance found 11 refunds with no recorded reason or approver. |
| CSMs surprised | Enterprise plan changes sometimes happen without the account's CSM knowing. |

## Constraints

- **The helpdesk and CRM stay.** The solution has to work alongside existing systems, not replace them.
- **Agents are not technical.** Anything they use must fit into how they already work: a draft and a recommendation they can accept, edit or reject.
- **Money and data need a human.** Refunds and credits above $250, plan downgrades on Enterprise accounts, data export and data deletion requests (GDPR: identity must be verified, 30-day deadline) all need named approval.
- **Customer data stays minimal.** Only the fields needed for a decision may be sent to an AI provider, and only under a data processing agreement.
- **Pilot first.** During the pilot, no message is sent to a customer without an agent reviewing it.
- **Every action is explainable.** For any action, compliance must be able to see what the request was, what evidence was used, what was proposed, who approved it and what happened.

## Success metrics

| Metric | Today | Pilot target |
|---|---|---|
| Time from request to a ready draft | n/a (manual) | under 2 minutes |
| Agent handle time per ticket | ~18 min | 30% lower |
| Drafts accepted with no or minor edits | n/a | 85% or more |
| Request classification accuracy (on a labelled eval set) | n/a | 90% or more |
| Actions with a complete audit trace | partial | 100% |
| High-risk actions executed without approval | unknown | 0 |

## What is deliberately not automated

- **Sending replies.** The system drafts; an agent sends. This can relax per category once draft acceptance is measured and stays high.
- **Refunds and credits above $250, Enterprise downgrades, data export and deletion.** The system prepares them and routes them for approval. It never executes them on its own judgment.
- **Security incidents, legal threats, and churn or escalation conversations.** These are flagged and handed to a human immediately, with no drafted commitment.
- **Policy decisions.** The model can recommend an action, but whether an action is allowed is decided by written rules in code, not by the model.

## Request mix (sample week, ~1,600 requests)

| Category | Share | Typical example | Usually needs approval? |
|---|---|---|---|
| How-to / product question | 38% | "How do I set recurring jobs for a client?" | No |
| Access and users | 21% | "Our admin left; we're locked out of SSO." | Sometimes (ownership change) |
| Billing | 18% | "Charged twice, please refund." | Above $250 |
| Bug report | 15% | "Dispatch map won't load on Android." | No |
| Plan change | 5% | "Downgrade us to Growth next month." | Enterprise only |
| Data request | 3% | "Export all our job history" / "Delete our data" | Always |
