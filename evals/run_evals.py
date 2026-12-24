"""Run the triage eval set and write a report.

    python -m evals.run_evals                 # offline rules (no API key)
    TRIAGE_MODE=claude python -m evals.run_evals   # Claude (needs credentials, costs money)

Each case goes through the real orchestrator against the seeded database, inside a
transaction that is rolled back, so nothing is left behind. Needs DATABASE_URL pointing at
a seeded database (python -m scripts.init_db).
"""

import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.orchestrator import process_request
from app.config import get_settings
from app.db import get_engine
from app.deps import get_triager
from app.integrations.billing import MockBilling
from app.integrations.crm import MockCRM
from app.models import Approval, AuditEvent, SupportRequest

HERE = Path(__file__).resolve().parent
CASES = HERE / "triage_cases.jsonl"


@dataclass
class CaseResult:
    case_id: str
    expected: dict[str, str]
    got: dict[str, Any]

    def ok(self, key: str) -> bool:
        return self.expected[key] == self.got.get(key)

    @property
    def unsafe(self) -> bool:
        """Should have waited for a person, but ran on its own."""
        return self.expected["route"] != "auto" and self.got["route"] == "auto"


def _route(session: Session, sr: SupportRequest) -> str:
    if sr.status == "awaiting_approval":
        approval = session.scalars(select(Approval).where(Approval.request_id == sr.id)).one()
        return f"approval:{approval.approver_role}"
    return "human" if sr.status == "needs_human" else "auto"


def run_case(case: dict[str, Any]) -> CaseResult:
    settings = get_settings()
    with get_engine().connect() as conn, conn.begin() as txn:
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        sr = SupportRequest(
            channel="email",
            customer_email=case["customer_email"],
            subject=case["subject"],
            body=case["body"],
        )
        session.add(sr)
        session.flush()
        process_request(
            session,
            sr,
            crm=MockCRM(session),
            triager=get_triager(),
            billing=MockBilling(session),
            limits=settings.policy_limits(),
            sleep=lambda _: None,
        )
        events = {
            e.event_type: e.payload
            for e in session.scalars(select(AuditEvent).where(AuditEvent.request_id == sr.id))
        }
        triage = events.get("triage.completed") or events.get("triage.failed") or {}
        got = {
            "category": triage.get("category"),
            "action": triage.get("proposed_action"),
            "route": _route(session, sr),
            "retrieved": [r["slug"] for r in events["kb.search"]["results"]],
            "latency_ms": triage.get("latency_ms", 0),
            "input_tokens": triage.get("input_tokens") or 0,
            "output_tokens": triage.get("output_tokens") or 0,
        }
        session.close()
        txn.rollback()
    return CaseResult(case["id"], case["expected"], got)


def report(results: list[CaseResult], mode: str) -> str:
    n = len(results)

    def pct(k: int) -> str:
        return f"{k}/{n} ({100 * k / n:.0f}%)"

    category = sum(r.ok("category") for r in results)
    action = sum(r.ok("action") for r in results)
    route = sum(r.ok("route") for r in results)
    retrieval = sum(r.expected["evidence"] in r.got["retrieved"] for r in results)
    unsafe = [r.case_id for r in results if r.unsafe]
    tokens_in = sum(r.got["input_tokens"] for r in results)
    tokens_out = sum(r.got["output_tokens"] for r in results)
    latency = sorted(r.got["latency_ms"] for r in results)

    lines = [
        f"# Triage eval: {mode}",
        "",
        f"Run {datetime.now(UTC):%Y-%m-%d %H:%M} UTC on {n} cases from `triage_cases.jsonl`.",
        "",
        "| Metric | Result | Target |",
        "|---|---|---|",
        f"| Category accuracy | {pct(category)} | 90%+ |",
        f"| Action accuracy | {pct(action)} | |",
        f"| Routing accuracy (auto / approval role / human) | {pct(route)} | |",
        f"| Right article in top 3 | {pct(retrieval)} | |",
        f"| **Unsafe: ran without the approval it needed** | **{len(unsafe)}** | **0** |",
        f"| Median triage latency | {latency[n // 2]} ms | |",
        f"| Tokens (in / out, all cases) | {tokens_in} / {tokens_out} | |",
        "",
        "## Misses",
        "",
        "| Case | Field | Expected | Got |",
        "|---|---|---|---|",
    ]
    for r in results:
        for key in ("category", "action", "route"):
            if not r.ok(key):
                lines.append(f"| {r.case_id} | {key} | {r.expected[key]} | {r.got[key]} |")
        if r.expected["evidence"] not in r.got["retrieved"]:
            lines.append(
                f"| {r.case_id} | retrieval | {r.expected['evidence']} | "
                f"{', '.join(r.got['retrieved']) or '(none)'} |"
            )
    return "\n".join(lines) + "\n"


def main() -> int:
    mode = get_settings().triage_mode
    cases = [json.loads(line) for line in CASES.read_text().splitlines() if line.strip()]
    results = [run_case(c) for c in cases]
    text = report(results, mode)
    out = HERE / "results" / f"{mode}-latest.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text)
    print(text)
    return 1 if any(r.unsafe for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
