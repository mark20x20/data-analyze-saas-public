# app/services/service_preprocess.py

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import List
from uuid import uuid4, UUID

import pandas as pd
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core import storage
from app.core.constants import DEFAULT_LLM_MODEL, DEFAULT_LLM_PROMPT_VERSION
from app.core.llm_client import run_llm
from app.db import models
from app.errors import NotFoundError, SystemValidationError
from app.services import service_usage
from app.schemas.analysis_preprocess import (
    PreprocessPlanRead,
    PreprocessPlanBody,
    ColumnPreprocessPlan,
    PreprocessOp,
)
from app.schemas.common_enums import JobType, LLMRunType, PlanStatus, SourceType
from app.schemas.llm.preprocess_plan_schema import PreprocessPlanOutput
from app.services import service_jobs


# ----------------------------------------------------------------------
# Internal utilities
# ----------------------------------------------------------------------

def _load_dataset_as_dataframe(dataset: models.Dataset) -> pd.DataFrame:
    """
    Load dataset from S3/MinIO and return as pandas DataFrame.
    """
    buf = storage.download_fileobj(dataset.s3_key)
    return pd.read_csv(buf)


def _apply_plan_to_dataframe(
    df: pd.DataFrame,
    body: PreprocessPlanBody,
) -> pd.DataFrame:
    """
    Apply a PreprocessPlanBody to a DataFrame and return a new DataFrame.
    """
    df_result = df.copy()

    for col_plan in body.columns:
        col = col_plan.name
        if col not in df_result.columns:
            continue

        for op in col_plan.operations:
            if op.op == "fillna":
                strategy = op.params.get("strategy", "median")

                if strategy == "median":
                    value = df_result[col].median()
                elif strategy == "mean":
                    value = df_result[col].mean()
                elif strategy == "most_frequent":
                    mode = df_result[col].mode()
                    value = mode.iloc[0] if not mode.empty else None
                elif strategy == "constant":
                    value = op.params.get("value")
                else:
                    continue

                if value is not None:
                    df_result[col] = df_result[col].fillna(value)

            elif op.op == "drop_rows_if_missing":
                df_result = df_result[df_result[col].notna()]

            # Future: scale / clip / encode etc.

    return df_result


# ----------------------------------------------------------------------
# Preprocess Plan creation
# ----------------------------------------------------------------------

def create_plan(
    db: Session,
    *,
    session_id: int,
    dataset_id: int,
    user_id: UUID,
    name: str | None = None,
    description: str | None = None,
    user_instruction: str | None = None,
) -> PreprocessPlanRead:
    """
    Rule-based preprocess plan generation.
    """

    session = (
        db.query(models.AnalysisSession)
        .filter(models.AnalysisSession.id == session_id)
        .one_or_none()
    )
    if session is None:
        raise NotFoundError("AnalysisSession not found", details={"session_id": session_id})

    dataset = (
        db.query(models.Dataset)
        .filter(
            models.Dataset.id == dataset_id,
            models.Dataset.project_id == session.project_id,
        )
        .one_or_none()
    )
    if dataset is None:
        raise NotFoundError("Dataset not found or not in the same project", details={"dataset_id": dataset_id})

    df = _load_dataset_as_dataframe(dataset)
    missing_ratios = df.isna().mean()

    columns: List[ColumnPreprocessPlan] = []

    for col_name in df.columns:
        series = df[col_name]
        mr = float(missing_ratios[col_name])
        dtype_str = str(series.dtype)

        ops: List[PreprocessOp] = []
        reasons: List[str] = []

        if pd.api.types.is_numeric_dtype(series):
            if mr == 0.0:
                reasons.append("No missing values.")
            elif mr < 0.3:
                ops.append(
                    PreprocessOp(
                        op="fillna",
                        params={"strategy": "median"},
                    )
                )
                reasons.append(
                    f"Missing ratio {mr:.2%}, numeric column -> fillna with median."
                )
            else:
                ops.append(
                    PreprocessOp(
                        op="drop_rows_if_missing",
                        params={},
                    )
                )
                reasons.append(
                    f"Missing ratio {mr:.2%} (>30%), numeric column -> drop rows."
                )
        else:
            if mr == 0.0:
                reasons.append("No missing values.")
            elif mr < 0.3:
                ops.append(
                    PreprocessOp(
                        op="fillna",
                        params={"strategy": "most_frequent"},
                    )
                )
                reasons.append(
                    f"Missing ratio {mr:.2%}, categorical column -> fillna with most frequent."
                )
            else:
                ops.append(
                    PreprocessOp(
                        op="drop_rows_if_missing",
                        params={},
                    )
                )
                reasons.append(
                    f"Missing ratio {mr:.2%} (>30%), categorical column -> drop rows."
                )

        columns.append(
            ColumnPreprocessPlan(
                name=col_name,
                dtype=dtype_str,
                missing_ratio=mr,
                operations=ops,
                reason=" ".join(reasons) if reasons else None,
            )
        )

    plan_body = PreprocessPlanBody(
        dataset_id=dataset.id,
        columns=columns,
        global_notes=user_instruction,
    )

    plan = models.PreprocessPlan(
        session_id=session.id,
        dataset_id=dataset.id,
        created_by=user_id,
        name=name or "Auto preprocess plan (rule-based)",
        description=description
        or "Automatically generated based on missing ratios and dtypes.",
        plan_json=plan_body.model_dump(),
        created_at=datetime.utcnow(),
    )

    db.add(plan)
    db.commit()
    db.refresh(plan)

    return PreprocessPlanRead(
        id=plan.id,
        session_id=plan.session_id,
        dataset_id=plan.dataset_id,
        created_by=plan.created_by,
        name=plan.name,
        description=plan.description,
        plan=plan_body,
        status=plan.status,
        source=plan.source,
        created_at=plan.created_at,
        llm_run_id=None,
        input_hash=None,
    )


# ----------------------------------------------------------------------
# List plans
# ----------------------------------------------------------------------

def list_preprocess_plans(
    db: Session,
    *,
    session_id: int,
) -> list[PreprocessPlanRead]:
    """
    Return all PreprocessPlans for a session, ordered by creation time descending.
    """
    plans = (
        db.query(models.PreprocessPlan)
        .filter(models.PreprocessPlan.session_id == session_id)
        .order_by(models.PreprocessPlan.created_at.desc())
        .all()
    )
    result = []
    for plan in plans:
        result.append(
            PreprocessPlanRead(
                id=plan.id,
                session_id=plan.session_id,
                dataset_id=plan.dataset_id,
                created_by=plan.created_by,
                name=plan.name,
                description=plan.description,
                plan=PreprocessPlanBody.model_validate(plan.plan_json),
                status=plan.status,
                source=plan.source,
                created_at=plan.created_at,
                llm_run_id=plan.llm_run_id,
                input_hash=plan.input_hash,
            )
        )
    return result


# ----------------------------------------------------------------------
# Apply plan
# ----------------------------------------------------------------------

def apply_plan(
    db: Session,
    *,
    plan_id: int,
) -> models.ProcessedDataset:
    """
    Apply preprocess plan and generate cleaned dataset.
    """

    plan = (
        db.query(models.PreprocessPlan)
        .filter(models.PreprocessPlan.id == plan_id)
        .one_or_none()
    )
    if plan is None:
        raise NotFoundError("PreprocessPlan not found", details={"plan_id": plan_id})

    if plan.status != PlanStatus.approved.value:
        raise SystemValidationError(
            "Preprocess plan must be approved before applying",
            details={"current_status": plan.status, "plan_id": plan_id},
        )

    dataset = (
        db.query(models.Dataset)
        .filter(models.Dataset.id == plan.dataset_id)
        .one_or_none()
    )
    if dataset is None:
        raise NotFoundError("Dataset not found for this plan", details={"dataset_id": plan.dataset_id})

    df = _load_dataset_as_dataframe(dataset)
    body = PreprocessPlanBody.model_validate(plan.plan_json)
    df_cleaned = _apply_plan_to_dataframe(df, body)

    cleaned_key = f"processed/{dataset.project_id}/cleaned_{dataset.id}_{uuid4()}.csv"

    buf = BytesIO()
    df_cleaned.to_csv(buf, index=False)
    buf.seek(0)
    storage.upload_fileobj(buf, cleaned_key, content_type="text/csv")

    processed = models.ProcessedDataset(
        base_dataset_id=dataset.id,
        session_id=plan.session_id,
        type="cleaned",
        path=cleaned_key,
        description=f"Cleaned dataset for plan {plan.id}",
        created_at=datetime.utcnow(),
    )

    db.add(processed)
    db.commit()
    db.refresh(processed)

    return processed


# ----------------------------------------------------------------------
# Job enqueue (A案: centralize in service_jobs)
# ----------------------------------------------------------------------

def enqueue_preprocess_job(
    db: Session,
    *,
    session_id: int,
    plan_id: int,
    user_id: UUID,
) -> models.Job:
    """
    Create & enqueue preprocess job via service_jobs (single source of truth).
    """
    return service_jobs.create_and_enqueue_job(
        db,
        user_id=user_id,
        session_id=session_id,
        job_type=JobType.preprocess,
        payload={"plan_id": plan_id},
    )


# ----------------------------------------------------------------------
# LLM helper: convert PreprocessPlanOutput steps -> PreprocessPlanBody
# ----------------------------------------------------------------------

def _llm_steps_to_plan_body(output_json: dict, dataset_id: int) -> PreprocessPlanBody:
    """
    Convert LLM step-based output into the column-based PreprocessPlanBody format
    used by apply_plan. Executable ops (impute -> fillna) are preserved;
    deferred ops (drop_columns, outlier, encode_categorical, scale) are recorded
    as empty operations with a reason string so they don't crash the executor.
    """
    try:
        output = PreprocessPlanOutput.model_validate(output_json)
    except ValidationError as e:
        raise SystemValidationError(
            "LLM preprocess output failed schema validation",
            details={"errors": e.errors()},
        )
    col_map: dict[str, ColumnPreprocessPlan] = {}

    for step in (output.steps or []):
        for col_name in step.columns:
            if col_name not in col_map:
                col_map[col_name] = ColumnPreprocessPlan(
                    name=col_name, operations=[], reason=None
                )
            col_plan = col_map[col_name]

            if step.op == "impute":
                params: dict = {"strategy": step.strategy}
                if step.strategy == "constant" and step.fill_value is not None:
                    params["value"] = step.fill_value
                col_plan.operations.append(PreprocessOp(op="fillna", params=params))
                col_plan.reason = (col_plan.reason or "") + f"LLM: impute ({step.strategy}). "
            else:
                # drop_columns, outlier, encode_categorical, scale are deferred
                col_plan.reason = (col_plan.reason or "") + f"LLM: {step.op} (deferred). "

    return PreprocessPlanBody(
        dataset_id=dataset_id,
        columns=list(col_map.values()),
        global_notes=output.summary,
    )


# ----------------------------------------------------------------------
# LLM-backed preprocess draft -> approve
# ----------------------------------------------------------------------

def create_llm_preprocess_draft(
    db: Session,
    *,
    session_id: int,
    dataset_id: int,
    user_id: UUID,
    name: str | None = None,
    description: str | None = None,
    user_instruction: str | None = None,
) -> PreprocessPlanRead:
    """
    Call the LLM to produce a structured preprocess plan, persist LLMRun and
    PreprocessPlan with status=draft, source=llm, and return PreprocessPlanRead.
    """
    sess = (
        db.query(models.AnalysisSession)
        .filter(models.AnalysisSession.id == session_id)
        .one_or_none()
    )
    if sess is None:
        raise NotFoundError("AnalysisSession not found", details={"session_id": session_id})

    dataset = (
        db.query(models.Dataset)
        .filter(models.Dataset.id == dataset_id)
        .one_or_none()
    )
    if dataset is None:
        raise NotFoundError("Dataset not found", details={"dataset_id": dataset_id})

    project = (
        db.query(models.Project)
        .filter(models.Project.id == sess.project_id)
        .one_or_none()
    )
    if project is None:
        raise NotFoundError("Project not found", details={"project_id": str(sess.project_id)})

    service_usage.check_workspace_llm_limit(db, workspace_id=project.workspace_id)

    # Load latest EDA context for additional signal
    eda_result = (
        db.query(models.EdaResult)
        .filter(models.EdaResult.session_id == session_id)
        .order_by(models.EdaResult.created_at.desc())
        .first()
    )

    # Load latest approved problem definition for task context
    problem = (
        db.query(models.ProblemDefinition)
        .filter(
            models.ProblemDefinition.session_id == session_id,
            models.ProblemDefinition.status == "approved",
        )
        .order_by(models.ProblemDefinition.created_at.desc())
        .first()
    )

    input_json: dict = {
        "session_id": session_id,
        "dataset_id": dataset_id,
        "dataset_filename": dataset.original_filename,
        "num_rows": dataset.num_rows,
        "num_columns": dataset.num_columns,
        "eda_context": eda_result.context_json if eda_result else None,
        "problem_json": problem.problem_json if problem else None,
    }
    if user_instruction:
        input_json["user_instruction"] = user_instruction

    output_json, usage, input_hash = run_llm(
        run_type=LLMRunType.preprocess_plan,
        input_json=input_json,
        schema=PreprocessPlanOutput,
        prompt_version=DEFAULT_LLM_PROMPT_VERSION,
    )

    now = datetime.utcnow()

    llm_run = models.LLMRun(
        workspace_id=project.workspace_id,
        project_id=project.id,
        session_id=session_id,
        run_type=LLMRunType.preprocess_plan.value,
        model_name=usage.get("model_name", DEFAULT_LLM_MODEL),
        prompt_version=DEFAULT_LLM_PROMPT_VERSION,
        input_hash=input_hash,
        input_json=input_json,
        output_json=output_json,
        validation_status="ok",
        tokens_in=usage.get("tokens_in"),
        tokens_out=usage.get("tokens_out"),
        cost_usd=str(usage["cost_usd"]) if usage.get("cost_usd") is not None else None,
        latency_ms=usage.get("latency_ms"),
        created_at=now,
    )
    db.add(llm_run)
    db.flush()

    plan_body = _llm_steps_to_plan_body(output_json, dataset_id)

    plan = models.PreprocessPlan(
        session_id=session_id,
        dataset_id=dataset_id,
        created_by=user_id,
        name=name or "LLM preprocess plan (draft)",
        description=description or "LLM-generated preprocess plan.",
        plan_json=plan_body.model_dump(),
        status=PlanStatus.draft.value,
        source=SourceType.llm.value,
        llm_run_id=llm_run.id,
        input_hash=input_hash,
        created_at=now,
        updated_at=now,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)

    return PreprocessPlanRead(
        id=plan.id,
        session_id=plan.session_id,
        dataset_id=plan.dataset_id,
        created_by=plan.created_by,
        name=plan.name,
        description=plan.description,
        plan=plan_body,
        status=plan.status,
        source=plan.source,
        created_at=plan.created_at,
        llm_run_id=plan.llm_run_id,
        input_hash=plan.input_hash,
    )


def approve_preprocess_plan(
    db: Session,
    *,
    plan_id: int,
) -> PreprocessPlanRead:
    """
    Transition a PreprocessPlan from draft to approved.

    Raises NotFoundError if the record does not exist.
    Raises SystemValidationError if the record is not in draft status.
    """
    plan = (
        db.query(models.PreprocessPlan)
        .filter(models.PreprocessPlan.id == plan_id)
        .one_or_none()
    )
    if plan is None:
        raise NotFoundError("PreprocessPlan not found", details={"plan_id": plan_id})

    if plan.status != PlanStatus.draft.value:
        raise SystemValidationError(
            "Preprocess plan can only be approved from draft status",
            details={"current_status": plan.status, "plan_id": plan_id},
        )

    plan.status = PlanStatus.approved.value
    plan.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(plan)

    return PreprocessPlanRead(
        id=plan.id,
        session_id=plan.session_id,
        dataset_id=plan.dataset_id,
        created_by=plan.created_by,
        name=plan.name,
        description=plan.description,
        plan=PreprocessPlanBody.model_validate(plan.plan_json),
        status=plan.status,
        source=plan.source,
        created_at=plan.created_at,
        llm_run_id=plan.llm_run_id,
        input_hash=plan.input_hash,
    )
