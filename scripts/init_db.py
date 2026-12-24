"""Create the database tables and load the fictional seed data.

Run:  python -m scripts.init_db        (safe to run more than once)

v0.1 creates tables directly from the models. v0.2 replaces this with Alembic
migrations, so schema changes become versioned and reviewable (see BUILD_PLAN.md).
"""

import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import Base, get_engine
from app.models import Account, Contact, KnowledgeArticle

SEED_DIR = Path(__file__).resolve().parent.parent / "data" / "seed"


def _parse_article(path: Path) -> KnowledgeArticle:
    """Read a markdown file with a small 'key: value' header between --- lines."""
    raw = path.read_text(encoding="utf-8")
    _, header, body = raw.split("---", 2)
    meta = dict(line.split(":", 1) for line in header.strip().splitlines())
    return KnowledgeArticle(
        slug=path.stem,
        title=meta["title"].strip(),
        category=meta["category"].strip(),
        body=body.strip(),
    )


def seed(session: Session) -> None:
    data = json.loads((SEED_DIR / "accounts.json").read_text(encoding="utf-8"))
    for a in data["accounts"]:
        session.merge(Account(**{**a, "mrr_usd": Decimal(a["mrr_usd"])}))
    session.flush()

    existing_emails = set(session.scalars(select(Contact.email)))
    for c in data["contacts"]:
        if c["email"] not in existing_emails:
            session.add(Contact(**c))

    existing_slugs = set(session.scalars(select(KnowledgeArticle.slug)))
    for path in sorted((SEED_DIR / "kb").glob("*.md")):
        if path.stem not in existing_slugs:
            session.add(_parse_article(path))
    session.commit()


def init_db(engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session)


if __name__ == "__main__":
    init_db()
    print("Database ready: tables created and seed data loaded.")
