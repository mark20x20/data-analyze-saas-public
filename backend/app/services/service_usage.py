# app/services/service_usage.py

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.constants import LLM_RUN_LIMIT_PER_WORKSPACE
from app.db import models
from app.errors import UsageLimitError
from app.schemas.usage import RunTypeUsageRead, WorkspaceUsageSummaryRead


def get_workspace_usage(
    db: Session,
    *,
    workspace_id: UUID,
    period_start: Optional[datetime] = None,
    period_end: Optional[datetime] = None,
) -> WorkspaceUsageSummaryRead:
    """
    Aggregate llm_runs for a workspace, grouped by run_type.

    Token counts are summed in SQL. cost_usd is accumulated in Python because
    the column is stored as String(32) and is currently always NULL — SQL-level
    SUM would require a CAST that may silently drop NULL rows. Python-side
    accumulation is safe for both NULL and future non-NULL string values.

    Returns zeroed totals if no rows match.
    """
    query = (
        db.query(
            models.LLMRun.run_type,
            models.LLMRun.tokens_in,
            models.LLMRun.tokens_out,
            models.LLMRun.cost_usd,
        )
        .filter(models.LLMRun.workspace_id == workspace_id)
    )

    if period_start is not None:
        query = query.filter(models.LLMRun.created_at >= period_start)
    if period_end is not None:
        query = query.filter(models.LLMRun.created_at <= period_end)

    rows = query.all()

    # Accumulate per run_type in Python to handle String cost_usd safely
    buckets: dict[str, dict] = defaultdict(lambda: {
        "count": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd_total": 0.0,
    })

    for row in rows:
        b = buckets[row.run_type]
        b["count"] += 1
        b["tokens_in"] += row.tokens_in or 0
        b["tokens_out"] += row.tokens_out or 0
        if row.cost_usd is not None:
            try:
                b["cost_usd_total"] += float(row.cost_usd)
            except (ValueError, TypeError):
                pass  # malformed string; skip silently

    by_run_type = [
        RunTypeUsageRead(
            run_type=rt,
            count=data["count"],
            tokens_in=data["tokens_in"],
            tokens_out=data["tokens_out"],
            cost_usd_total=data["cost_usd_total"],
        )
        for rt, data in sorted(buckets.items())
    ]

    total_count = sum(r.count for r in by_run_type)
    total_tokens_in = sum(r.tokens_in for r in by_run_type)
    total_tokens_out = sum(r.tokens_out for r in by_run_type)
    total_cost_usd = sum(r.cost_usd_total for r in by_run_type)

    return WorkspaceUsageSummaryRead(
        workspace_id=workspace_id,
        period_start=period_start,
        period_end=period_end,
        by_run_type=by_run_type,
        total_count=total_count,
        total_tokens_in=total_tokens_in,
        total_tokens_out=total_tokens_out,
        total_cost_usd=total_cost_usd,
    )


def count_llm_runs(
    db: Session,
    *,
    workspace_id: UUID,
) -> int:
    """
    Return the total number of llm_runs rows for the given workspace.
    Uses a lean COUNT(*) query on the indexed workspace_id column.
    """
    return (
        db.query(models.LLMRun)
        .filter(models.LLMRun.workspace_id == workspace_id)
        .count()
    )


def check_workspace_llm_limit(
    db: Session,
    *,
    workspace_id: UUID,
) -> None:
    """
    Raise UsageLimitError if the workspace has reached LLM_RUN_LIMIT_PER_WORKSPACE.
    Call this before run_llm() in every LLM draft/generate service function.
    """
    current_count = count_llm_runs(db, workspace_id=workspace_id)
    if current_count >= LLM_RUN_LIMIT_PER_WORKSPACE:
        raise UsageLimitError(
            "This workspace has reached its LLM run limit.",
            details={
                "workspace_id": str(workspace_id),
                "current_count": current_count,
                "limit": LLM_RUN_LIMIT_PER_WORKSPACE,
            },
        )
