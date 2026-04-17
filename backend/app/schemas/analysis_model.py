from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common_enums import ExperimentStatus


class ModelConfig(BaseModel):
    """One model config: model name + hyperparameters."""

    name: str = Field(
        ...,
        description="Model identifier. e.g. 'linear_regression', 'random_forest_classifier'",
    )
    params: Dict[str, Any] = Field(
        default_factory=dict,
        description="Hyperparameters to pass to the estimator.",
    )


class ExperimentConfig(BaseModel):
    """Experiment configuration."""

    target_column: str = Field(..., description="Target column name in the dataset.")
    task_type: Literal["regression", "classification"] = Field(
        ...,
        description="Task type: 'regression' or 'classification'",
    )
    models: List[ModelConfig] = Field(
        default_factory=list,
        description="List of model configs. If empty, default presets may be used.",
    )
    test_size: float = Field(
        default=0.2,
        ge=0.05,
        le=0.5,
        description="Validation data ratio.",
    )
    random_state: int = Field(default=42, description="Random seed for splitting.")
    drop_columns: List[str] = Field(
        default_factory=list,
        description="Columns to drop before training (e.g. IDs, timestamps).",
    )


class RunExperimentRequest(BaseModel):
    """Request body for /analysis/model/run_experiment."""

    session_id: int
    processed_dataset_id: int
    name: Optional[str] = None
    description: Optional[str] = None
    config: ExperimentConfig


class ModelRunRead(BaseModel):
    id: int
    experiment_id: int
    model_name: str

    # NOTE:
    # model_runs.status も experiments と同じ体系なら ExperimentStatus でOK。
    status: ExperimentStatus

    params_json: Optional[Dict[str, Any]] = None
    metrics_json: Optional[Dict[str, Any]] = None
    fold_index: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ExperimentRead(BaseModel):
    id: int
    session_id: int
    processed_dataset_id: int

    name: str
    description: Optional[str] = None

    target_column: str
    task_type: str

    # ✅ Enum: /docs で候補リスト表示
    status: ExperimentStatus

    source: str = "manual"
    approved_at: Optional[datetime] = None

    created_by: UUID
    created_at: datetime
    updated_at: datetime

    model_runs: List[ModelRunRead] = []

    llm_run_id: Optional[UUID] = None
    input_hash: Optional[str] = None

    model_config = {"from_attributes": True}


class ExperimentDraftRequest(BaseModel):
    """Request body for POST /analysis/model/draft (LLM-backed experiment config proposal)."""

    session_id: int
    processed_dataset_id: int
    name: Optional[str] = None
    description: Optional[str] = None
    user_instruction: Optional[str] = None
