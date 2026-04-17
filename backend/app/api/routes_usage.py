# app/api/routes_usage.py

from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.schemas.usage import WorkspaceUsageSummaryRead
from app.services.service_authz import require_workspace_access
from app.services import service_usage

router = APIRouter(prefix="/workspaces", tags=["usage"])


@router.get("/{workspace_id}/usage", response_model=WorkspaceUsageSummaryRead)
def get_workspace_usage(
    workspace_id: UUID,
    period_start: Optional[datetime] = Query(
        None,
        description="Filter from this datetime inclusive (ISO 8601, e.g. 2025-01-01T00:00:00)",
    ),
    period_end: Optional[datetime] = Query(
        None,
        description="Filter to this datetime inclusive (ISO 8601, e.g. 2025-12-31T23:59:59)",
    ),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """
    Return LLM usage summary for the specified workspace.

    Aggregates llm_runs by run_type, reporting token counts and cost totals.
    Optionally scoped to a date range via period_start / period_end.
    Access is restricted to the workspace owner.
    """
    require_workspace_access(db=db, workspace_id=workspace_id, current_user=user)
    return service_usage.get_workspace_usage(
        db,
        workspace_id=workspace_id,
        period_start=period_start,
        period_end=period_end,
    )
