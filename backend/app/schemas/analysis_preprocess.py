# app/schemas/analysis_preprocess.py

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


# ---- internal structures for plan_json ----


class PreprocessOp(BaseModel):
    """One preprocessing operation for a column."""
    op: str = Field(
        ...,
        description="Operation name, e.g. 'fillna', 'drop_rows'"
    )
    params: Dict[str, Any] = Field(default_factory=dict)


class ColumnPreprocessPlan(BaseModel):
    """Plan for one column."""
    name: str
    dtype: Optional[str] = None
    missing_ratio: Optional[float] = None
    operations: List[PreprocessOp] = Field(default_factory=list)
    reason: Optional[str] = None


class PreprocessPlanBody(BaseModel):
    """Whole plan structure stored in plan_json."""
    dataset_id: int
    columns: List[ColumnPreprocessPlan] = Field(default_factory=list)
    global_notes: Optional[str] = None


# ---- API request/response models ----


class PreprocessPlanCreateRequest(BaseModel):
    """
    Request body for creating a preprocess plan (auto / rule-based / LLM).
    """
    session_id: int
    dataset_id: int
    # 「この列は必ず残したい」などの補足指示
    user_instruction: Optional[str] = None
    # 必要ならフロントから明示的に付ける名前・説明
    name: Optional[str] = None
    description: Optional[str] = None


class PreprocessPlanRead(BaseModel):
    """Preprocess plan read model."""
    id: int
    session_id: int
    dataset_id: int
    created_by: UUID
    name: str
    description: Optional[str]
    plan: PreprocessPlanBody
    status: str
    source: str
    created_at: datetime
    llm_run_id: Optional[UUID] = None
    input_hash: Optional[str] = None

    model_config = {"from_attributes": True}


class ApplyPreprocessRequest(BaseModel):
    """Request body to apply a plan."""
    plan_id: int
