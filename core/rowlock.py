"""SKIP LOCKED row-claiming, shared by every queue-like table more than one
worker process can be polling at once: the ingest queue (core/worker.py),
alert retries (core/alerts.py) and notification retries (core/notify.py).

Postgres only. SQLite has no row-level locking and already serialises
writers process-wide, so the single-node dev setup this falls back to needs
nothing extra to stay correct — it just can't run two workers concurrently
in the first place.
"""

from backend.db import IS_SQLITE


def skip_locked(query):
    """FOR UPDATE SKIP LOCKED on Postgres, so a row another worker's
    transaction already holds is left for it instead of being waited on or,
    worse, claimed twice; a no-op on SQLite."""
    if IS_SQLITE:
        return query
    return query.with_for_update(skip_locked=True)
