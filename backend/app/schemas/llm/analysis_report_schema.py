# app/schemas/llm/analysis_report_schema.py
from __future__ import annotations

from typing import Dict, List, Optional, Literal
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.llm.base import LLMOutputBase


class ReportSection(BaseModel):
    """
    One section of an analysis report.
    """
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1)
    body: str = Field(..., min_length=1)
    bullets: List[str] = Field(default_factory=list)


class AnalysisReportOutput(LLMOutputBase):
    """
    Final analysis report (human-readable but structured).
    """
    model_config = ConfigDict(extra="forbid")

    session_id: int
    experiment_id: int

    detail_level: Literal["short", "full"]

    overview: ReportSection

    data_quality: Optional[ReportSection] = None
    model_performance: Optional[ReportSection] = None
    feature_insights: Optional[ReportSection] = None
    limitations: Optional[ReportSection] = None
    next_actions: Optional[ReportSection] = None

    extra_sections: Dict[str, ReportSection] = Field(default_factory=dict)
