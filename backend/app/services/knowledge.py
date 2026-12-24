"""Knowledge base search.

v0.1 uses PostgreSQL full-text search: fast, free, no extra service, and a fair
baseline to measure against. v0.2 adds vector search with pgvector and combines the two
("hybrid search"); the eval set decides whether that is actually better. See DECISIONS.md.
"""

import re

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import KnowledgeHit

# The to_tsvector(...) expression must match the GIN index in models.py exactly,
# otherwise Postgres can't use the index.
_SEARCH_SQL = text(
    """
    SELECT slug, title, category,
           ts_headline('english', body, query,
                       'MaxWords=30, MinWords=10, StartSel=**, StopSel=**') AS snippet,
           ts_rank(to_tsvector('english', title || ' ' || body), query) AS score
    FROM kb_articles, websearch_to_tsquery('english', :q) AS query
    WHERE to_tsvector('english', title || ' ' || body) @@ query
    ORDER BY score DESC, slug
    LIMIT :limit
    """
)

# websearch_to_tsquery ANDs every word, so a long customer message rarely matches as a
# whole. As a fallback we OR the words together, which finds partial matches.
_FALLBACK_SQL = text(
    """
    SELECT slug, title, category,
           ts_headline('english', body, query,
                       'MaxWords=30, MinWords=10, StartSel=**, StopSel=**') AS snippet,
           ts_rank(to_tsvector('english', title || ' ' || body), query) AS score
    FROM kb_articles, to_tsquery('english', :q) AS query
    WHERE to_tsvector('english', title || ' ' || body) @@ query
    ORDER BY score DESC, slug
    LIMIT :limit
    """
)


def search(session: Session, query: str, limit: int = 5) -> list[KnowledgeHit]:
    query = query.strip()
    if not query:
        return []
    rows = session.execute(_SEARCH_SQL, {"q": query, "limit": limit}).mappings().all()
    if not rows:
        words = re.findall(r"[a-z0-9]+", query.lower())
        if words:
            or_query = " | ".join(words)
            rows = session.execute(_FALLBACK_SQL, {"q": or_query, "limit": limit}).mappings().all()
    return [
        KnowledgeHit(
            slug=r["slug"],
            title=r["title"],
            category=r["category"],
            snippet=r["snippet"],
            score=round(float(r["score"]), 4),
        )
        for r in rows
    ]
