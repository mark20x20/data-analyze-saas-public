# backend/app/schemas/analysis_report.py

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ReportSection(BaseModel):
    """
    レポートの 1 セクション。
    例: type="overview", "data_quality", "model_result", "recommendation" など
    """

    type: str = Field(..., description="Section type identifier.")
    title: str
    body: str


class AnalysisReportRead(BaseModel):
    id: int
    experiment_id: int
    mode: str
    lang: str
    title: str
    summary: Optional[str] = None
    content_json: Dict[str, Any]
    status: str
    source: str
    created_by: UUID
    created_at: datetime
    llm_run_id: Optional[UUID] = None
    input_hash: Optional[str] = None

    model_config = {"from_attributes": True}


class GenerateReportRequest(BaseModel):
    """
    /analysis/report/generate 用
    """

    experiment_id: int
    mode: str = Field(
        default="short",
        description="Report detail level. e.g. 'short' or 'detailed'",
    )
    lang: str = Field(
        default="ja",
        description="Language code. 'ja' or 'en'",
    )


class GenerateReportDraftRequest(BaseModel):
    """
    /analysis/report/draft 用 (LLM-backed generation)
    """

    experiment_id: int
    mode: str = Field(
        default="full",
        description="Report detail level. e.g. 'short' or 'full'",
    )
    lang: str = Field(
        default="ja",
        description="Language code. 'ja' or 'en'",
    )
    user_instruction: Optional[str] = Field(
        default=None,
        description="Optional user instruction to guide the LLM report generation.",
    )
