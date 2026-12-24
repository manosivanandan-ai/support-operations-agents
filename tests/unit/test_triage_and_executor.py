"""Unit tests for triage implementations, retries and the mock billing tool."""

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.agent.prompts import EvidenceArticle
from app.agent.schemas import Category
from app.agent.triage import ClaudeTriager, OfflineTriager, TriageInput
from app.integrations.billing import IntegrationError, MockBilling, TransientIntegrationError
from app.policy.risk import ActionType
from app.services.executor import with_retries
from tests.fakes import triage_result

ARTICLE = EvidenceArticle("refund-policy", "Refund and credit policy", "Refunds go back. More.")


def request(body: str, subject: str = "Help") -> TriageInput:
    return TriageInput(
        subject=subject, body=body, account_summary="Plan: growth.", evidence=[ARTICLE]
    )


# --- Offline rules ---


def test_offline_finds_refund_and_amount() -> None:
    result = OfflineTriager().triage(request("Charged twice, please refund $129.00")).result
    assert result is not None
    assert result.proposed_action == ActionType.ISSUE_REFUND
    assert result.amount_usd == 129.0


def test_offline_flags_legal_threats_for_a_human() -> None:
    result = OfflineTriager().triage(request("Refund now or our lawyer gets involved")).result
    assert result is not None and result.needs_human


def test_offline_spots_data_deletion() -> None:
    result = OfflineTriager().triage(request("Please delete all our data")).result
    assert result is not None and result.proposed_action == ActionType.DELETE_DATA


def test_offline_defaults_to_how_to_reply() -> None:
    result = OfflineTriager().triage(request("How do recurring jobs work?")).result
    assert result is not None
    assert result.category == Category.HOW_TO
    assert result.proposed_action == ActionType.SEND_REPLY


# --- Claude triager, with a fake client (no network) ---


class FakeClient:
    def __init__(self, response: Any) -> None:
        self.calls: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))
        self._response = response

    def _parse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._response


def fake_response(stop_reason: str = "end_turn", parsed: Any = None) -> Any:
    return SimpleNamespace(
        stop_reason=stop_reason,
        parsed_output=parsed,
        model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
    )


def test_claude_triager_sends_schema_and_returns_result() -> None:
    client = FakeClient(fake_response(parsed=triage_result()))
    outcome = ClaudeTriager(client).triage(request("Charged twice"))

    assert outcome.result is not None and outcome.error is None
    assert (outcome.input_tokens, outcome.output_tokens) == (1200, 300)
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_format"].__name__ == "TriageResult"
    assert call["output_config"] == {"effort": "low"}
    assert call["fallbacks"] == "default"
    assert "refund-policy" in call["messages"][0]["content"]


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_claude_triager_turns_bad_stops_into_errors(stop_reason: str) -> None:
    client = FakeClient(fake_response(stop_reason=stop_reason, parsed=triage_result()))
    outcome = ClaudeTriager(client).triage(request("Charged twice"))
    assert outcome.result is None
    assert outcome.error == stop_reason


def test_claude_triager_handles_missing_output() -> None:
    outcome = ClaudeTriager(FakeClient(fake_response(parsed=None))).triage(request("Hi"))
    assert outcome.error == "no_parsed_output"


# --- Retries ---


def test_retries_transient_errors_with_backoff() -> None:
    sleeps: list[float] = []
    calls = {"n": 0}

    def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise TransientIntegrationError("timeout")
        return "ok"

    assert with_retries(flaky, sleep=sleeps.append) == ("ok", 3)
    assert sleeps == [0.5, 1.0]


def test_gives_up_after_three_transient_errors() -> None:
    def always_down() -> str:
        raise TransientIntegrationError("timeout")

    with pytest.raises(TransientIntegrationError):
        with_retries(always_down, sleep=lambda _: None)


def test_does_not_retry_permanent_errors() -> None:
    calls = {"n": 0}

    def rejected() -> str:
        calls["n"] += 1
        raise IntegrationError("bad request")

    with pytest.raises(IntegrationError):
        with_retries(rejected, sleep=lambda _: None)
    assert calls["n"] == 1


# --- Mock billing ---


def test_same_idempotency_key_never_refunds_twice(db_session: Session) -> None:
    billing = MockBilling(db_session)
    args = {"account_id": "ACC-1002", "amount_usd": Decimal("49"), "reason": "test"}
    first = billing.issue_refund(**args, idempotency_key="req-1:issue_refund")
    second = billing.issue_refund(**args, idempotency_key="req-1:issue_refund")
    assert first == second
