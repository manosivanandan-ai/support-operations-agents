"""Triage: turn a support request plus its context into a validated TriageResult.

Two implementations share one interface:
- ClaudeTriager calls Claude with structured outputs. This is the product.
- OfflineTriager uses simple keyword rules. It lets the demo, the tests and the eval
  baseline run with no API key, and it is the number Claude has to beat.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic
from pydantic import ValidationError

from app.agent.prompts import (
    SYSTEM_PROMPT,
    TRIAGE_PROMPT_VERSION,
    EvidenceArticle,
    build_user_message,
)
from app.agent.schemas import Category, TriageResult
from app.policy.risk import ActionType


@dataclass(frozen=True)
class TriageInput:
    subject: str
    body: str
    account_summary: str
    evidence: list[EvidenceArticle]


@dataclass
class TriageOutcome:
    """Everything the audit log needs to know about one triage call."""

    triager: str
    prompt_version: str
    latency_ms: int
    result: TriageResult | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


class Triager(Protocol):
    def triage(self, request: TriageInput) -> TriageOutcome: ...


class ClaudeTriager:
    """Calls Claude and returns its answer as a validated TriageResult.

    Any failure (API error, refusal, cut-off or invalid answer) comes back as an outcome
    with `error` set and no result. The orchestrator then hands the request to a person,
    so a model problem never turns into a wrong action.
    """

    def __init__(
        self,
        client: Any,
        model: str = "claude-opus-5-5",
        effort: str = "low",
        max_tokens: int = 4000,
    ) -> None:
        self._client = client
        self._model = model
        self._effort = effort
        self._max_tokens = max_tokens

    def triage(self, request: TriageInput) -> TriageOutcome:
        started = time.perf_counter()

        def outcome(**kwargs: Any) -> TriageOutcome:
            return TriageOutcome(
                triager="claude",
                prompt_version=TRIAGE_PROMPT_VERSION,
                latency_ms=int((time.perf_counter() - started) * 1000),
                **kwargs,
            )

        user_message = build_user_message(
            subject=request.subject,
            body=request.body,
            account_summary=request.account_summary,
            evidence=request.evidence,
        )
        try:
            response = self._client.beta.messages.parse(
                model=self._model,
                max_tokens=self._max_tokens,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_message}],
                output_format=TriageResult,
                output_config={"effort": self._effort},
                # If the model declines on policy grounds, let the API retry on its
                # default fallback model instead of failing the request.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.APIConnectionError as exc:
            return outcome(error=f"connection_error: {exc}")
        except anthropic.APIStatusError as exc:
            return outcome(error=f"api_error_{exc.status_code}")
        except ValidationError as exc:
            return outcome(error=f"invalid_output: {exc.error_count()} validation errors")

        usage = getattr(response, "usage", None)
        common: dict[str, Any] = {
            "model": getattr(response, "model", self._model),
            "input_tokens": getattr(usage, "input_tokens", None),
            "output_tokens": getattr(usage, "output_tokens", None),
        }
        if response.stop_reason == "refusal":
            return outcome(error="refusal", **common)
        if response.stop_reason == "max_tokens":
            return outcome(error="max_tokens", **common)
        result = response.parsed_output
        if result is None:
            return outcome(error="no_parsed_output", **common)
        return outcome(result=result, **common)


# --- Offline rules -------------------------------------------------------------------

_AMOUNT = re.compile(r"\$\s?(\d{1,6}(?:,\d{3})*(?:\.\d{2})?)")
_HUMAN_SIGNALS = ("lawyer", "legal action", "sue ", "breach", "hacked", "fraud", "chargeback")
_PLANS = ("starter", "growth", "enterprise")
_STOPWORDS = {"this", "that", "with", "from", "have", "your", "will", "what", "when", "they"}


class OfflineTriager:
    """Keyword rules. Deliberately simple: a baseline, not the product."""

    def triage(self, request: TriageInput) -> TriageOutcome:
        started = time.perf_counter()
        text = f"{request.subject}\n{request.body}".lower()
        category, action, amount, target = self._classify(text)

        human_reason = next((f"Mentions '{s.strip()}'" for s in _HUMAN_SIGNALS if s in text), None)
        top = request.evidence[0] if request.evidence else None
        draft = (
            "Hi,\n\nThanks for getting in touch. "
            + (f"{self._best_sentence(top.body, text)} " if top else "")
            + "A member of our team will follow up shortly.\n\nFieldlight Support"
        )
        result = TriageResult(
            category=category,
            confidence=0.5,
            proposed_action=action,
            amount_usd=amount,
            target_plan=target,
            evidence_slugs=[top.slug] if top else [],
            needs_human=human_reason is not None,
            needs_human_reason=human_reason,
            draft_reply=draft,
            rationale="Keyword rules (offline triage).",
        )
        return TriageOutcome(
            triager="offline",
            prompt_version="offline-rules-v1",
            result=result,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    @staticmethod
    def _best_sentence(article: str, request_text: str) -> str:
        """The article sentence that shares the most words with the request, so a question
        about downgrading quotes the line about downgrades, not the first line."""

        def stems(value: str) -> set[str]:
            words = re.findall(r"[a-z]+", value.lower())
            return {w[:5] for w in words if len(w) >= 4 and w not in _STOPWORDS}

        wanted = stems(request_text)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", article) if s.strip()]
        best = max(sentences, key=lambda s: len(stems(s) & wanted), default="")
        return best if best.endswith((".", "!", "?")) else f"{best}."

    @staticmethod
    def _classify(text: str) -> tuple[Category, ActionType, float | None, str | None]:
        if any(w in text for w in ("delete our data", "delete all our data", "erase")):
            return Category.DATA_REQUEST, ActionType.DELETE_DATA, None, None
        if "export" in text and "data" in text:
            return Category.DATA_REQUEST, ActionType.EXPORT_DATA, None, None
        if any(w in text for w in ("refund", "charged twice", "double charge")):
            match = _AMOUNT.search(text)
            amount = float(match.group(1).replace(",", "")) if match else None
            return Category.BILLING, ActionType.ISSUE_REFUND, amount, None
        if any(w in text for w in ("invoice", "receipt", "billing")):
            return Category.BILLING, ActionType.SEND_REPLY, None, None
        if "downgrade" in text or "upgrade" in text:
            target = next((p for p in _PLANS if f"to {p}" in text), None)
            return Category.PLAN_CHANGE, ActionType.CHANGE_PLAN, None, target
        if "admin" in text and any(w in text for w in ("left", "leaving", "no longer")):
            return Category.ACCESS, ActionType.TRANSFER_ADMIN, None, None
        if any(w in text for w in ("locked out", "sso", "log in", "login", "password")):
            return Category.ACCESS, ActionType.SEND_REPLY, None, None
        if any(w in text for w in ("not loading", "won't load", "error", "crash", "bug", "blank")):
            return Category.BUG, ActionType.SEND_REPLY, None, None
        return Category.HOW_TO, ActionType.SEND_REPLY, None, None
