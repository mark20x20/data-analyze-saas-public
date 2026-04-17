# app/schemas/llm/problem_definition_schema.py
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.llm.base import LLMOutputBase


class ProblemTarget(BaseModel):
    """
    What to predict / analyze.
    """
    model_config = ConfigDict(extra="forbid")

    column: str = Field(..., min_length=1, description="Target column name in the dataset")
    positive_label: Optional[str] = Field(
        default=None,
        description="For binary classification only. e.g., 'yes' / '1' / 'churn'",
    )


class ProblemDefinitionOutput(LLMOutputBase):
    """
    Strict schema for LLM output: problem definition.

    NOTE:
      - Inherits LLMOutputBase, so it MUST include:
        assumptions (List[str]), evidence (List[EvidenceItem]), warnings_ack (WarningsAck)
      - extra fields are forbidden.
    """
    model_config = ConfigDict(extra="forbid")

    # Core
    task_type: Literal["classification", "regression"] = Field(
        ...,
        description="Type of supervised learning task",
    )
    target: ProblemTarget = Field(...)

    # Optional but useful
    primary_metric: Optional[str] = Field(
        default=None,
        description="Preferred evaluation metric name (e.g. 'auc', 'f1', 'rmse')",
    )
    time_split: bool = Field(
        default=False,
        description="Whether time-based split should be used (leakage risk).",
    )

    # Constraints / notes
    constraints: List[str] = Field(
        default_factory=list,
        description="Business or data constraints, e.g. 'must be explainable', 'no PII features'.",
    )
