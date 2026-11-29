from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from sqlmodel import Session

# Must run before AIModelRouter is constructed below: it reads provider API keys
# via os.getenv() at construction time.
load_dotenv()

from backend.models import Issue, Project, User  # noqa: E402
from backend.routers.auth import current_user  # noqa: E402
from core.ai_router import AIModelRouter  # noqa: E402

# Single process-lifetime instance. Used by the AI triage layer (explaining a
# stack trace), which is never on the ingest path.
ai_router = AIModelRouter()


def get_ai_router() -> AIModelRouter:
    return ai_router


def owned_project(session: Session, user: User, project_id: int) -> Project:
    """The caller's project, or 404.

    404 rather than 403 for a project that exists but belongs to someone else:
    a distinct status is itself an oracle for which project ids are real.
    A project with no owner (created before accounts existed, on an install
    with more than one account) matches no user id, so it is reachable by
    nobody until `scripts/claim_projects.py` assigns it.
    """
    project = session.get(Project, project_id)
    if not project or project.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def owned_issue(session: Session, user: User, issue_id: int) -> Issue:
    """The issue, only if the caller owns the project it belongs to."""
    issue = session.get(Issue, issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")
    project = session.get(Project, issue.project_id)
    if not project or project.owner_id != user.id:
        # Same 404 as a missing issue, for the same reason.
        raise HTTPException(status_code=404, detail="Issue not found")
    return issue
