"""Run one helpdesk sync from the command line.

Run:  python -m scripts.sync_helpdesk

Needs HELPDESK and HUBSPOT_TOKEN in the environment (see docs/HUBSPOT_SETUP.md).
"""

import json

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.deps import get_helpdesk, get_triager
from app.integrations.billing import MockBilling
from app.integrations.crm import MockCRM
from app.services.helpdesk_sync import sync_once


def main() -> None:
    settings = get_settings()
    helpdesk = get_helpdesk()
    if helpdesk is None:
        raise SystemExit("No helpdesk configured: set HELPDESK=hubspot and HUBSPOT_TOKEN.")
    with Session(get_engine()) as session:
        report = sync_once(
            session,
            helpdesk,
            crm=MockCRM(session),
            triager=get_triager(),
            billing=MockBilling(session),
            limits=settings.policy_limits(),
            lookback_hours=settings.helpdesk_lookback_hours,
        )
    print(json.dumps(report.as_dict(), indent=2))


if __name__ == "__main__":
    main()
