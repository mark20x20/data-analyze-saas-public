# app/schemas/llm/feature_plan_schema.py
from __future__ import annotations

from typing import List, Optional, Literal, Union
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.llm.base import LLMOutputBase


# -------------------------
# Step schemas (discriminated union by "op")
# -------------------------

class NumericTransformStep(BaseModel):
    """
    Apply numeric transforms to one or more columns.
    Examples: log1p, sqrt, zscore, clip
    """
    model_config = ConfigDict(extra="forbid")

    op: Literal["numeric_transform"] = "numeric_transform"
    columns: List[str] = Field(..., min_length=1)
    method: Literal["log1p", "sqrt", "zscore", "clip"] = Field(...)
    # For clip only (optional)
    clip_min: Optional[float] = None
    clip_max: Optional[float] = None
    reason: str = Field(..., min_length=1)


class BinningStep(BaseModel):
    """
    Convert numeric columns into bins.
    """
    model_config = ConfigDict(extra="forbid")

    op: Literal["binning"] = "binning"
    column: str = Field(..., min_length=1)
    strategy: Literal["quantile", "uniform", "custom"] = Field(...)
    bins: Optional[int] = Field(default=None, ge=2)
    edges: Optional[List[float]] = None  # for custom
    reason: str = Field(..., min_length=1)


class CategoricalEncodingStep(BaseModel):
    """
    Encode categorical columns.
    """
    model_config = ConfigDict(extra="forbid")

    op: Literal["categorical_encoding"] = "categorical_encoding"
    columns: List[str] = Field(..., min_length=1)
    method: Literal["one_hot", "ordinal"] = Field(...)
    handle_unknown: Literal["ignore", "error"] = "ignore"
    reason: str = Field(..., min_length=1)


class InteractionStep(BaseModel):
    """
    Create interaction features between columns.
    """
    model_config = ConfigDict(extra="forbid")

    op: Literal["interaction"] = "interaction"
    left: str = Field(..., min_length=1)
    right: str = Field(..., min_length=1)
    method: Literal["multiply", "divide", "add", "subtract"] = Field(...)
    new_column: Optional[str] = None
    reason: str = Field(..., min_length=1)


class AggregationStep(BaseModel):
    """
    Group-by aggregation feature.
    Example: group_col=customer_id, agg_col=amount -> mean/sum/etc
    """
    model_config = ConfigDict(extra="forbid")

    op: Literal["aggregation"] = "aggregation"
    group_col: str = Field(..., min_length=1)
    agg_col: str = Field(..., min_length=1)
    agg_func: Literal["mean", "sum", "min", "max", "count", "nunique"] = Field(...)
    new_column: Optional[str] = None
    reason: str = Field(..., min_length=1)


FeatureStep = Union[
    NumericTransformStep,
    BinningStep,
    CategoricalEncodingStep,
    InteractionStep,
    AggregationStep,
]


# -------------------------
# Output schema
# -------------------------

class FeaturePlanOutput(LLMOutputBase):
    """
    Strict output for FeaturePlan.
    """
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1)
    steps: List[FeatureStep] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)
