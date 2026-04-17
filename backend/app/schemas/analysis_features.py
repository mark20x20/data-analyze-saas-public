# backend/app/schemas/analysis_features.py

from typing import List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, Field
from datetime import datetime

FeatureOpType = Literal[
    "log",
    "ratio",
    "diff",
    "one_hot",
    "bucketize",
    "datetime_extract",
]

class FeatureOp(BaseModel):
    op_type: FeatureOpType = Field(..., description="Type of feature operation")
    params: dict = Field(
        default_factory=dict,
        description="Additional parameters (e.g. denominator column for ratio)"
    )

class FeatureSpec(BaseModel):
    name: str = Field(..., description="Name of the new feature column")
    description: Optional[str] = Field(None, description="Human-readable description")
    source_columns: List[str] = Field(
        ..., description="Columns used to create this feature"
    )
    operations: List[FeatureOp] = Field(
        ..., description="List of operations applied in order"
    )

class FeaturePlanBody(BaseModel):
    processed_dataset_id: int
    features: List[FeatureSpec]
    global_notes: Optional[str] = None

class FeaturePlanCreateRequest(BaseModel):
    session_id: int
    processed_dataset_id: int
    name: Optional[str] = None
    description: Optional[str] = None
    user_instruction: Optional[str] = None

class FeaturePlanRead(BaseModel):
    id: int
    session_id: int
    processed_dataset_id: int
    created_by: UUID
    name: str
    description: Optional[str]
    plan: FeaturePlanBody
    status: str
    source: str
    created_at: datetime
    llm_run_id: Optional[UUID] = None
    input_hash: Optional[str] = None

    model_config = {"from_attributes": True}

class ApplyFeatureRequest(BaseModel):
    plan_id: int
