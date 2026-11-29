from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import UniqueConstraint
from sqlmodel import SQLModel, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    password_hash: str
    created_at: datetime = Field(default_factory=_utcnow)



class AuthSession(SQLModel, table=True):
    """Opaque server-side session. Deleting the row logs the user out."""

    id: Optional[int] = Field(default=None, primary_key=True)
    token: str = Field(index=True, unique=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    expires_at: datetime
    created_at: datetime = Field(default_factory=_utcnow)


class Project(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    # Ships in browser bundles by design: authorises "submit an event to this
    # project" and nothing else.
    public_key: str = Field(index=True, unique=True)
    # Nullable so projects created before auth existed keep working.
    owner_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    created_at: datetime = Field(default_factory=_utcnow)


class Issue(SQLModel, table=True):
    """A group of crashes sharing one fingerprint."""

    __table_args__ = (UniqueConstraint("project_id", "fingerprint", name="uq_issue_group"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    fingerprint: str = Field(index=True)

    type: str
    value: str
    culprit: str = ""
    level: str = "error"
    status: str = "unresolved"  # unresolved | resolved | ignored | regressed

    # Denormalised on purpose: the issue list must never COUNT(*) over events.
    times_seen: int = 1
    first_seen: datetime = Field(default_factory=_utcnow)
    last_seen: datetime = Field(default_factory=_utcnow, index=True)
    last_alert_at: Optional[datetime] = None

    # LLM triage verdict (see core/triage.py). NULL until someone asks for it;
    # stored so asking again is free and the list can sort by severity.
    ai_severity: Optional[str] = None
    ai_confidence: Optional[float] = None
    ai_root_cause: Optional[str] = None
    ai_fix: Optional[str] = None
    ai_model: Optional[str] = None
    ai_explained_at: Optional[datetime] = None


class AlertRule(SQLModel, table=True):
    """When to notify. `kind` picks the trigger; threshold/window apply to 'volume'."""

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)

    kind: str = "new_issue"  # new_issue | regression | volume
    threshold: int = 100  # events within the window, for kind='volume'
    window_s: int = 300
    # The whole point of the product: one alert per issue per cooldown, however
    # many events arrive in between.
    cooldown_s: int = 3600

    channel: str = "console"  # console | webhook
    target: Optional[str] = None  # webhook URL
    enabled: bool = True
    created_at: datetime = Field(default_factory=_utcnow)


class Alert(SQLModel, table=True):
    """A notification that actually fired — the audit trail for '1 alert sent'."""

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    issue_id: int = Field(foreign_key="issue.id", index=True)
    rule_id: Optional[int] = Field(default=None, foreign_key="alertrule.id")

    kind: str
    reason: str
    channel: str
    delivered: bool = True
    # Events seen at the moment it fired, so the UI can show "1 alert, N events".
    times_seen_at_fire: int = 0
    created_at: datetime = Field(default_factory=_utcnow, index=True)

    # Retry state for channel='webhook'. A console alert delivers inline (it's
    # a log line, nothing to retry) and never touches these. A webhook alert
    # used to deliver inline too — a slow or dead endpoint held up the worker
    # processing the *next* crash event, and a failed delivery was simply
    # forgotten, never retried. Both fixed by making delivery its own pass,
    # queued here rather than in the middle of grouping.
    attempts: int = 0
    next_attempt_at: Optional[datetime] = Field(default=None, index=True)


class PendingEvent(SQLModel, table=True):
    """The ingest queue.

    Ingest writes one row here and returns; a background worker drains it. The
    queue is a table rather than Redis so the project needs no extra service,
    while keeping the property that matters: the request thread never
    fingerprints, groups, or evaluates alerts.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    event_id: str = Field(index=True)
    payload: str  # the raw EventIngest JSON

    attempts: int = 0
    # Set while a worker holds the row, so two workers cannot claim the same one.
    locked_at: Optional[datetime] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=_utcnow, index=True)


class SeenEvent(SQLModel, table=True):
    """Dedup ledger: one row per accepted event_id.

    Kept separate from `event` because that table is *sampled* — past the
    retention threshold no row is written at all, so dedup silently stopped
    working exactly where it matters most, and an SDK retry after a timeout
    permanently inflated a busy issue's count. Dedup has to cover every event;
    payload storage does not.

    The unique constraint, not a preceding SELECT, is what makes this correct:
    two workers racing the same event_id both attempt the insert and exactly
    one wins.
    """

    __table_args__ = (UniqueConstraint("project_id", "event_id", name="uq_seen_event"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    # Client-generated UUID.
    event_id: str = Field(index=True)
    # The group this event counted towards. Stored rather than issue_id so a
    # duplicate can resolve the issue without the row ever holding a NULL:
    # the fingerprint is known before any row is written.
    fingerprint: str
    received_at: datetime = Field(default_factory=_utcnow, index=True)


class Event(SQLModel, table=True):
    """One sampled occurrence, with the full payload kept for debugging."""

    id: Optional[int] = Field(default=None, primary_key=True)
    issue_id: int = Field(foreign_key="issue.id", index=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    # Client-generated UUID. Dedup lives in SeenEvent, not here — this table is
    # sampled, so it cannot answer "have we already counted this?".
    event_id: str = Field(index=True)

    payload: str  # JSON: frames, breadcrumbs, request/user context
    release: Optional[str] = None
    environment: str = "production"
    received_at: datetime = Field(default_factory=_utcnow, index=True)
