# app/services/service_features.py

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Optional
from uuid import UUID
import uuid

import numpy as np
import pandas as pd
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.constants import DEFAULT_LLM_MODEL, DEFAULT_LLM_PROMPT_VERSION
from app.core.llm_client import run_llm
from app.core.storage import download_fileobj, upload_fileobj
from app.db import models
from app.errors import AuthzError, NotFoundError, SystemValidationError
from app.services import service_usage
from app.schemas.analysis_features import FeaturePlanBody, FeaturePlanRead, FeatureSpec, FeatureOp
from app.schemas.common_enums import JobType, LLMRunType, PlanStatus, SourceType
from app.schemas.llm.feature_plan_schema import FeaturePlanOutput
from app.services import service_jobs

BUCKET_PREFIX_FEATURES = "features"


def create_rule_based_feature_plan(
    db: Session,
    *,
    session_id: int,
    processed_dataset_id: int,
    user_id: UUID,
    name: str | None = None,
    description: Optional[str] = None,
) -> FeaturePlanRead:
    """
    Create a rule-based feature plan based on a cleaned dataset.
    """
    name = name or "Auto feature plan (rule-based)"
    processed = (
        db.query(models.ProcessedDataset)
        .filter(models.ProcessedDataset.id == processed_dataset_id)
        .first()
    )
    if not processed:
        raise NotFoundError("ProcessedDataset not found", details={"processed_dataset_id": processed_dataset_id})

    # Load cleaned data from S3/MinIO
    buf = download_fileobj(processed.path)
    df = pd.read_csv(buf)

    features: list[FeatureSpec] = []

    numeric_cols = df.select_dtypes(include=["number"]).columns.tolist()
    object_cols = df.select_dtypes(include=["object", "category"]).columns.tolist()

    # Simple log features
    for col in numeric_cols:
        if (df[col] > 0).all():
            features.append(
                FeatureSpec(
                    name=f"log_{col}",
                    description=f"log transform of {col}",
                    source_columns=[col],
                    operations=[FeatureOp(op_type="log", params={})],
                )
            )

    # Simple one-hot for low-cardinality categoricals
    for col in object_cols:
        if df[col].nunique(dropna=True) <= 10:
            features.append(
                FeatureSpec(
                    name=f"onehot_{col}",
                    description=f"one-hot encoding for {col}",
                    source_columns=[col],
                    operations=[FeatureOp(op_type="one_hot", params={})],
                )
            )

    body = FeaturePlanBody(
        processed_dataset_id=processed_dataset_id,
        features=features,
        global_notes="Rule-based feature plan generated from cleaned dataset.",
    )

    plan = models.FeaturePlan(
        session_id=session_id,
        processed_dataset_id=processed_dataset_id,
        created_by=user_id,
        name=name,
        description=description,
        plan_json=body.model_dump(),
        created_at=datetime.utcnow(),
    )

    plan.updated_at = datetime.utcnow()
    plan.status = PlanStatus.draft.value
    plan.source = SourceType.rule_based.value

    db.add(plan)
    db.commit()
    db.refresh(plan)

    return FeaturePlanRead(
        id=plan.id,
        session_id=plan.session_id,
        processed_dataset_id=plan.processed_dataset_id,
        created_by=plan.created_by,
        name=plan.name,
        description=plan.description,
        plan=body,
        status=plan.status,
        source=plan.source,
        created_at=plan.created_at,
        llm_run_id=None,
        input_hash=None,
    )


def list_feature_plans(
    db: Session,
    *,
    session_id: int,
) -> list[FeaturePlanRead]:
    """
    Return all FeaturePlans for a session, ordered by creation time descending.
    """
    plans = (
        db.query(models.FeaturePlan)
        .filter(models.FeaturePlan.session_id == session_id)
        .order_by(models.FeaturePlan.created_at.desc())
        .all()
    )
    result = []
    for plan in plans:
        result.append(
            FeaturePlanRead(
                id=plan.id,
                session_id=plan.session_id,
                processed_dataset_id=plan.processed_dataset_id,
                created_by=plan.created_by,
                name=plan.name,
                description=plan.description,
                plan=FeaturePlanBody.model_validate(plan.plan_json),
                status=plan.status,
                source=plan.source,
                created_at=plan.created_at,
                llm_run_id=plan.llm_run_id,
                input_hash=plan.input_hash,
            )
        )
    return result


def _build_features_s3_key(session_id: int) -> str:
    uid = uuid.uuid4()
    return f"{BUCKET_PREFIX_FEATURES}/{session_id}/features_{uid}.csv"


def _df_to_bytesio(df: pd.DataFrame) -> BytesIO:
    buf = BytesIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    return buf


def apply_feature_plan(
    db: Session,
    *,
    plan_id: int,
) -> models.ProcessedDataset:
    """
    Apply FeaturePlan to its target cleaned dataset and create a new ProcessedDataset(type="features").
    """
    plan: models.FeaturePlan = (
        db.query(models.FeaturePlan)
        .filter(models.FeaturePlan.id == plan_id)
        .first()
    )
    if not plan:
        raise NotFoundError("FeaturePlan not found", details={"plan_id": plan_id})

    if plan.status != PlanStatus.approved.value:
        raise SystemValidationError(
            "Feature plan must be approved before applying",
            details={"current_status": plan.status, "plan_id": plan_id},
        )

    processed_cleaned = (
        db.query(models.ProcessedDataset)
        .filter(models.ProcessedDataset.id == plan.processed_dataset_id)
        .first()
    )
    if not processed_cleaned:
        raise NotFoundError("Base cleaned ProcessedDataset not found", details={"processed_dataset_id": plan.processed_dataset_id})

    # Load cleaned data
    buf = download_fileobj(processed_cleaned.path)
    df = pd.read_csv(buf)

    body = FeaturePlanBody.model_validate(plan.plan_json)

    # Apply each feature spec
    for spec in body.features:
        df = _apply_feature_spec(df, spec)

    # Save new features dataset
    new_key = _build_features_s3_key(plan.session_id)
    out_buf = _df_to_bytesio(df)
    upload_fileobj(out_buf, new_key, content_type="text/csv")

    features_dataset = models.ProcessedDataset(
        base_dataset_id=processed_cleaned.base_dataset_id,
        session_id=plan.session_id,
        # ProcessedDataset.type is a string in DB; keep enum as canonical source
        type=JobType.features.value,
        path=new_key,
        description=f"Features generated from plan {plan.id}",
        created_at=datetime.utcnow(),
    )

    if hasattr(features_dataset, "updated_at"):
        features_dataset.updated_at = datetime.utcnow()

    # Optional metadata_json
    if hasattr(features_dataset, "metadata_json"):
        features_dataset.metadata_json = {
            "feature_plan_id": plan.id,
            "created_features_count": len(body.features),
        }

    db.add(features_dataset)
    db.commit()
    db.refresh(features_dataset)

    # Update plan.status to applied (only if exists)
    if hasattr(plan, "status"):
        plan.status = PlanStatus.applied.value
        if hasattr(plan, "updated_at"):
            plan.updated_at = datetime.utcnow()
        db.add(plan)
        db.commit()

    return features_dataset


def _apply_feature_spec(df: pd.DataFrame, spec: FeatureSpec) -> pd.DataFrame:
    """
    Apply a single FeatureSpec to df.

    Current supported ops:
    - log
    - one_hot
    """
    op = spec.operations[0] if spec.operations else None
    if not op:
        return df

    if op.op_type == "log":
        col = spec.source_columns[0]
        df[spec.name] = (df[col] + 1e-6).apply(
            lambda x: pd.NA if pd.isna(x) or x <= 0 else np.log(x)
        )

    elif op.op_type == "one_hot":
        col = spec.source_columns[0]
        dummies = pd.get_dummies(df[col], prefix=spec.name)
        df = pd.concat([df, dummies], axis=1)

    return df


def enqueue_feature_job(
    db: Session,
    *,
    session_id: int,
    plan_id: int,
    user_id: UUID,
) -> models.Job:
    """Create & enqueue a feature job via service_jobs (single source of truth)."""
    return service_jobs.create_and_enqueue_job(
        db,
        user_id=user_id,
        session_id=session_id,
        job_type=JobType.features,
        payload={"plan_id": plan_id},
    )


# ----------------------------------------------------------------------
# LLM helper: convert FeaturePlanOutput steps -> FeaturePlanBody
# ----------------------------------------------------------------------

def _llm_steps_to_feature_plan_body(output_json: dict, processed_dataset_id: int) -> FeaturePlanBody:
    """
    Convert LLM step-based FeaturePlanOutput into the FeaturePlanBody format
    consumed by apply_feature_plan.

    Executable mappings:
      - numeric_transform / log1p  -> FeatureOp(op_type="log")
      - categorical_encoding / one_hot -> FeatureOp(op_type="one_hot")

    Deferred (stored as empty operations with reason text, executor skips them safely):
      - numeric_transform / sqrt, zscore, clip
      - categorical_encoding / ordinal
      - binning, interaction, aggregation
    """
    try:
        output = FeaturePlanOutput.model_validate(output_json)
    except ValidationError as e:
        raise SystemValidationError(
            "LLM feature output failed schema validation",
            details={"errors": e.errors()},
        )

    features: list[FeatureSpec] = []

    for step in (output.steps or []):
        op = step.op

        if op == "numeric_transform":
            method = step.method
            if method == "log1p":
                for col in step.columns:
                    features.append(FeatureSpec(
                        name=f"log_{col}",
                        description=f"log1p transform of {col}. LLM: {step.reason}",
                        source_columns=[col],
                        operations=[FeatureOp(op_type="log", params={})],
                    ))
            else:
                # sqrt, zscore, clip — deferred
                for col in step.columns:
                    features.append(FeatureSpec(
                        name=f"{method}_{col}",
                        description=f"LLM: {method} transform of {col} (deferred). {step.reason}",
                        source_columns=[col],
                        operations=[],
                    ))

        elif op == "categorical_encoding":
            method = step.method
            if method == "one_hot":
                for col in step.columns:
                    features.append(FeatureSpec(
                        name=f"onehot_{col}",
                        description=f"one-hot encoding for {col}. LLM: {step.reason}",
                        source_columns=[col],
                        operations=[FeatureOp(op_type="one_hot", params={})],
                    ))
            else:
                # ordinal — deferred
                for col in step.columns:
                    features.append(FeatureSpec(
                        name=f"ordinal_{col}",
                        description=f"LLM: ordinal encoding for {col} (deferred). {step.reason}",
                        source_columns=[col],
                        operations=[],
                    ))

        elif op == "binning":
            features.append(FeatureSpec(
                name=f"bin_{step.column}",
                description=f"LLM: {step.strategy} binning of {step.column} (deferred). {step.reason}",
                source_columns=[step.column],
                operations=[],
            ))

        elif op == "interaction":
            new_col = step.new_column or f"{step.left}_{step.method}_{step.right}"
            features.append(FeatureSpec(
                name=new_col,
                description=(
                    f"LLM: {step.method} interaction of {step.left} and {step.right} (deferred). "
                    f"{step.reason}"
                ),
                source_columns=[step.left, step.right],
                operations=[],
            ))

        elif op == "aggregation":
            new_col = step.new_column or f"{step.agg_func}_{step.agg_col}_by_{step.group_col}"
            features.append(FeatureSpec(
                name=new_col,
                description=(
                    f"LLM: {step.agg_func}({step.agg_col}) grouped by {step.group_col} (deferred). "
                    f"{step.reason}"
                ),
                source_columns=[step.group_col, step.agg_col],
                operations=[],
            ))

    return FeaturePlanBody(
        processed_dataset_id=processed_dataset_id,
        features=features,
        global_notes=output.summary,
    )


# ----------------------------------------------------------------------
# LLM-backed feature draft -> approve
# ----------------------------------------------------------------------

def create_llm_feature_draft(
    db: Session,
    *,
    session_id: int,
    processed_dataset_id: int,
    user_id: UUID,
    name: str | None = None,
    description: str | None = None,
    user_instruction: str | None = None,
) -> FeaturePlanRead:
    """
    Call the LLM to produce a structured feature plan, persist LLMRun and
    FeaturePlan with status=draft, source=llm, and return FeaturePlanRead.

    The full raw LLM output is stored in LLMRun.output_json.
    The converted FeaturePlanBody is stored in FeaturePlan.plan_json,
    keeping it compatible with apply_feature_plan.
    """
    sess = (
        db.query(models.AnalysisSession)
        .filter(models.AnalysisSession.id == session_id)
        .one_or_none()
    )
    if sess is None:
        raise NotFoundError("AnalysisSession not found", details={"session_id": session_id})

    processed = (
        db.query(models.ProcessedDataset)
        .filter(models.ProcessedDataset.id == processed_dataset_id)
        .one_or_none()
    )
    if processed is None:
        raise NotFoundError(
            "ProcessedDataset not found",
            details={"processed_dataset_id": processed_dataset_id},
        )

    if processed.session_id != session_id:
        raise AuthzError(
            "ProcessedDataset does not belong to the specified session",
            details={
                "processed_dataset_id": processed_dataset_id,
                "expected_session_id": session_id,
                "actual_session_id": processed.session_id,
            },
        )

    project = (
        db.query(models.Project)
        .filter(models.Project.id == sess.project_id)
        .one_or_none()
    )
    if project is None:
        raise NotFoundError("Project not found", details={"project_id": str(sess.project_id)})

    service_usage.check_workspace_llm_limit(db, workspace_id=project.workspace_id)

    # Latest EDA context for additional signal (optional)
    eda_result = (
        db.query(models.EdaResult)
        .filter(models.EdaResult.session_id == session_id)
        .order_by(models.EdaResult.created_at.desc())
        .first()
    )

    # Latest approved problem definition for task context (optional)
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
        "processed_dataset_id": processed_dataset_id,
        "eda_context": eda_result.context_json if eda_result else None,
        "problem_json": problem.problem_json if problem else None,
    }
    if user_instruction:
        input_json["user_instruction"] = user_instruction

    output_json, usage, input_hash = run_llm(
        run_type=LLMRunType.feature_plan,
        input_json=input_json,
        schema=FeaturePlanOutput,
        prompt_version=DEFAULT_LLM_PROMPT_VERSION,
    )

    now = datetime.utcnow()

    llm_run = models.LLMRun(
        workspace_id=project.workspace_id,
        project_id=project.id,
        session_id=session_id,
        run_type=LLMRunType.feature_plan.value,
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
    db.flush()  # get llm_run.id before creating FeaturePlan

    plan_body = _llm_steps_to_feature_plan_body(output_json, processed_dataset_id)

    plan = models.FeaturePlan(
        session_id=session_id,
        processed_dataset_id=processed_dataset_id,
        created_by=user_id,
        name=name or "LLM feature plan (draft)",
        description=description or "LLM-generated feature plan.",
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

    return FeaturePlanRead(
        id=plan.id,
        session_id=plan.session_id,
        processed_dataset_id=plan.processed_dataset_id,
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


def approve_feature_plan(
    db: Session,
    *,
    plan_id: int,
) -> FeaturePlanRead:
    """
    Transition a FeaturePlan from draft to approved.

    Raises NotFoundError if the record does not exist.
    Raises SystemValidationError if the record is not in draft status.
    """
    plan = (
        db.query(models.FeaturePlan)
        .filter(models.FeaturePlan.id == plan_id)
        .one_or_none()
    )
    if plan is None:
        raise NotFoundError("FeaturePlan not found", details={"plan_id": plan_id})

    if plan.status != PlanStatus.draft.value:
        raise SystemValidationError(
            "Feature plan can only be approved from draft status",
            details={"current_status": plan.status, "plan_id": plan_id},
        )

    plan.status = PlanStatus.approved.value
    plan.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(plan)

    return FeaturePlanRead(
        id=plan.id,
        session_id=plan.session_id,
        processed_dataset_id=plan.processed_dataset_id,
        created_by=plan.created_by,
        name=plan.name,
        description=plan.description,
        plan=FeaturePlanBody.model_validate(plan.plan_json),
        status=plan.status,
        source=plan.source,
        created_at=plan.created_at,
        llm_run_id=plan.llm_run_id,
        input_hash=plan.input_hash,
    )
