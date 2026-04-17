# app/schemas/llm/preprocess_plan_schema.py
from __future__ import annotations

from typing import Any, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.llm.base import LLMOutputBase


# ---- Step Definitions (strict, executable-ish) ----

class DropColumnsStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["drop_columns"] = "drop_columns"
    columns: List[str] = Field(..., min_length=1)
    reason: Optional[str] = None


class ImputeStep(BaseModel):
    """
    Missing value handling.
    strategy examples:
      - mean / median / most_frequent
      - constant (requires fill_value)
    """
    model_config = ConfigDict(extra="forbid")
    op: Literal["impute"] = "impute"
    columns: List[str] = Field(..., min_length=1)
    strategy: Literal["mean", "median", "most_frequent", "constant"]
    fill_value: Optional[Union[str, int, float, bool]] = None
    add_missing_flag: bool = True


class OutlierStep(BaseModel):
    """
    Outlier handling.
    method examples:
      - clip_iqr: clip to [Q1 - k*IQR, Q3 + k*IQR]
      - clip_percentile: clip by p_low/p_high
    """
    model_config = ConfigDict(extra="forbid")
    op: Literal["outlier"] = "outlier"
    columns: List[str] = Field(..., min_length=1)
    method: Literal["clip_iqr", "clip_percentile"]
    iqr_k: Optional[float] = 1.5
    p_low: Optional[float] = 0.01
    p_high: Optional[float] = 0.99


class EncodeCategoricalStep(BaseModel):
    """
    Categorical encoding.
    Note: we keep it simple for Phase2. You can expand later.
    """
    model_config = ConfigDict(extra="forbid")
    op: Literal["encode_categorical"] = "encode_categorical"
    columns: List[str] = Field(..., min_length=1)
    method: Literal["one_hot", "ordinal"]
    handle_unknown: Literal["ignore", "error"] = "ignore"


class ScaleStep(BaseModel):
    """
    Numeric scaling.
    """
    model_config = ConfigDict(extra="forbid")
    op: Literal["scale"] = "scale"
    columns: List[str] = Field(..., min_length=1)
    method: Literal["standard", "minmax", "robust"]


PreprocessStep = Union[
    DropColumnsStep,
    ImputeStep,
    OutlierStep,
    EncodeCategoricalStep,
    ScaleStep,
]


# ---- Output Schema ----

class PreprocessPlanOutput(LLMOutputBase):
    """
    Strict output for preprocess plan proposal.

    This schema is designed to be:
      - stable (few fields)
      - executable (steps list)
      - strict (extra forbidden)
    """
    model_config = ConfigDict(extra="forbid")

    # Plan intent
    summary: str = Field(..., min_length=1)

    # Where it applies (optional: you can make these required later)
    target_column: Optional[str] = None

    # Executable steps
    steps: List[PreprocessStep] = Field(default_factory=list)

    # Optional notes for the user / UI
    notes: List[str] = Field(default_factory=list)
