"""Carries out an allowed action through an integration, with retries for temporary errors."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.integrations.billing import BillingClient, IntegrationError, TransientIntegrationError
from app.policy.risk import ActionType

# Actions the system can carry out itself in v0.2. Everything else that the policy allows
# is prepared for an agent to do in the source system (and the audit log says so).
AUTOMATED_ACTIONS = {ActionType.ISSUE_REFUND, ActionType.APPLY_CREDIT}
NO_SYSTEM_CHANGE = {ActionType.SEND_REPLY, ActionType.ADD_INTERNAL_NOTE}


@dataclass
class ExecutionResult:
    status: str  # "executed" | "handoff" | "no_change" | "failed"
    attempts: int
    detail: dict[str, Any]


def with_retries[T](
    call: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay_s: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[T, int]:
    """Run `call`, retrying only TransientIntegrationError, waiting 0.5s, 1s, 2s... between
    tries. Returns the result and how many tries it took. Other errors are raised at once."""
    for attempt in range(1, attempts + 1):
        try:
            return call(), attempt
        except TransientIntegrationError:
            if attempt == attempts:
                raise
            sleep(base_delay_s * 2 ** (attempt - 1))
    raise AssertionError("unreachable")  # pragma: no cover


def execute_action(
    action: dict[str, Any],
    *,
    account_id: str | None,
    request_id: str,
    billing: BillingClient,
    sleep: Callable[[float], None] = time.sleep,
) -> ExecutionResult:
    action_type = ActionType(action["action_type"])

    if action_type in NO_SYSTEM_CHANGE:
        return ExecutionResult("no_change", 0, {"note": "Draft goes to an agent to review."})
    if action_type not in AUTOMATED_ACTIONS:
        return ExecutionResult(
            "handoff", 0, {"note": f"{action_type} is prepared for an agent to complete."}
        )
    if account_id is None:
        return ExecutionResult("failed", 0, {"error": "No account to refund."})

    amount = Decimal(str(action["amount_usd"]))
    try:
        refund_id, attempts = with_retries(
            lambda: billing.issue_refund(
                account_id=account_id,
                amount_usd=amount,
                reason=f"Support request {request_id}",
                idempotency_key=f"{request_id}:{action_type}",
            ),
            sleep=sleep,
        )
    except TransientIntegrationError as exc:
        return ExecutionResult("failed", 3, {"error": str(exc), "retryable": True})
    except IntegrationError as exc:
        return ExecutionResult("failed", 1, {"error": str(exc), "retryable": False})
    return ExecutionResult(
        "executed", attempts, {"refund_id": refund_id, "amount_usd": str(amount)}
    )
