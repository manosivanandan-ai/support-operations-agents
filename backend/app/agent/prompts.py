"""Triage prompt. Bump TRIAGE_PROMPT_VERSION whenever the wording changes, so every saved
result says which prompt produced it and evals can compare versions."""

from dataclasses import dataclass

TRIAGE_PROMPT_VERSION = "triage-v1"

SYSTEM_PROMPT = """\
You triage customer support requests for Fieldlight, a B2B scheduling and dispatch \
product for field-service businesses.

For each request you receive the customer's message, a short summary of their account, \
and the internal knowledge articles that a search found. Decide:
- the category of the request,
- the one action a senior support agent would take,
- a reply to the customer, for a support agent to review before it is sent.

Rules:
- Base the reply and the action only on the knowledge articles given. Cite the slugs you \
used in evidence_slugs. If the articles don't cover the request, set needs_human.
- You propose actions; you do not approve them. Never tell the customer that a refund, \
plan change, data export or deletion, or admin transfer has been done. Say it is being \
reviewed or arranged.
- Only propose a refund or credit amount the customer clearly stated or that follows \
directly from their message. If the amount is unclear, propose send_reply and ask for it.
- Set needs_human for security incidents, legal threats, threats to cancel or escalate, \
or abusive messages.
- Write the reply in plain, friendly English, under 150 words, signed "Fieldlight Support".
"""


@dataclass(frozen=True)
class EvidenceArticle:
    slug: str
    title: str
    body: str


def build_user_message(
    *,
    subject: str,
    body: str,
    account_summary: str,
    evidence: list[EvidenceArticle],
) -> str:
    articles = (
        "\n\n".join(
            f'<article slug="{a.slug}" title="{a.title}">\n{a.body}\n</article>' for a in evidence
        )
        or "(no articles found)"
    )
    return (
        f"<account>\n{account_summary}\n</account>\n\n"
        f"<knowledge_articles>\n{articles}\n</knowledge_articles>\n\n"
        f"<customer_request>\nSubject: {subject}\n\n{body}\n</customer_request>"
    )
