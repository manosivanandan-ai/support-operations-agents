"""Test doubles: a triager that returns whatever the test sets up."""

import time
from typing import Any

from app.agent.schemas import Category, TriageResult
from app.agent.triage import TriageInput, TriageOutcome
from app.policy.risk import ActionType


def triage_result(**overrides: Any) -> TriageResult:
    fields: dict[str, Any] = {
        "category": Category.BILLING,
        "confidence": 0.9,
        "proposed_action": ActionType.ISSUE_REFUND,
        "amount_usd": 49.0,
        "target_plan": None,
        "evidence_slugs": ["refund-policy"],
        "needs_human": False,
        "needs_human_reason": None,
        "draft_reply": "Hi, we're looking into the duplicate charge. Fieldlight Support",
        "rationale": "Customer reports a duplicate charge with a stated amount.",
    }
    fields.update(overrides)
    return TriageResult(**fields)


class FakeTriager:
    def __init__(self, result: TriageResult | None = None, error: str | None = None) -> None:
        self.result = result
        self.error = error
        self.inputs: list[TriageInput] = []

    def triage(self, request: TriageInput) -> TriageOutcome:
        self.inputs.append(request)
        started = time.perf_counter()
        return TriageOutcome(
            triager="fake",
            prompt_version="test",
            result=self.result,
            error=self.error,
            model="fake-model",
            input_tokens=100,
            output_tokens=50,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
