# app/schemas/usage.py

from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel


class RunTypeUsageRead(BaseModel):
    """Aggregated LLM usage for one run_type within a workspace."""

    run_type: str
    count: int
    tokens_in: int
    tokens_out: int
    cost_usd_total: float


class WorkspaceUsageSummaryRead(BaseModel):
    """Top-level usage summary for a workspace, optionally filtered by date range."""

    workspace_id: UUID
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    by_run_type: List[RunTypeUsageRead]
    total_count: int
    total_tokens_in: int
    total_tokens_out: int
    total_cost_usd: float
