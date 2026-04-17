# app/schemas/llm/experiment_config_schema.py
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.llm.base import LLMOutputBase


# -------------------------
# Model config (must match service_modeling._build_estimator supported names)
# -------------------------

ClassificationModelName = Literal[
    "logistic_regression",
    "random_forest_classifier",
]

RegressionModelName = Literal[
    "linear_regression",
    "random_forest_regressor",
]


class ModelConfig(BaseModel):
    """
    A single candidate model config.
    - name: must be one of supported estimator names in service_modeling.py
    - params: sklearn params dict (optional)
    """
    model_config = ConfigDict(extra="forbid")

    # name is validated later depending on task_type; keep as str here, validate in ExperimentConfigOutput
    name: str = Field(..., min_length=1)
    params: Dict[str, Any] = Field(default_factory=dict)


# -------------------------
# Output schema
# -------------------------

class ExperimentConfigOutput(LLMOutputBase):
    """
    Strict output for "experiment_config".
    This JSON is intended to be saved into experiments.config_json (or used to create ExperimentConfig).
    """
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1)

    task_type: Literal["classification", "regression"] = Field(...)
    target_column: str = Field(..., min_length=1)

    # Keep these aligned with service_modeling.train_test_split usage
    test_size: float = Field(0.2, ge=0.05, le=0.5)
    random_state: int = Field(42, ge=0, le=2_000_000_000)

    # Optional knobs (not used yet in current service_modeling, but safe to keep)
    stratify: Optional[bool] = Field(
        default=None,
        description="For classification only. If true, stratify split by target."
    )
    cv_folds: Optional[int] = Field(
        default=None,
        ge=2,
        le=10,
        description="If you later add CV. Not used in current service_modeling."
    )

    models: List[ModelConfig] = Field(..., min_length=1)

    notes: List[str] = Field(default_factory=list)

    # ---------- validators ----------
    @staticmethod
    def _allowed_model_names(task_type: str) -> set[str]:
        if task_type == "classification":
            return set(ClassificationModelName.__args__)  # type: ignore[attr-defined]
        return set(RegressionModelName.__args__)  # type: ignore[attr-defined]

    def model_post_init(self, __context: Any) -> None:
        allowed = self._allowed_model_names(self.task_type)
        bad = [m.name for m in self.models if m.name not in allowed]
        if bad:
            raise ValueError(
                f"Unsupported model name(s) for task_type='{self.task_type}': {bad}. "
                f"Allowed={sorted(list(allowed))}"
            )

        # If stratify is provided, only allow for classification
        if self.stratify is not None and self.task_type != "classification":
            raise ValueError("stratify can be used only when task_type='classification'.")
