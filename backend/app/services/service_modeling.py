# backend/app/services/service_modeling.py

from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import UUID

import numpy as np
import pandas as pd
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.constants import DEFAULT_LLM_MODEL, DEFAULT_LLM_PROMPT_VERSION
from app.core.llm_client import run_llm
from app.core.storage import download_fileobj
from app.db import models
from app.errors import AuthzError, NotFoundError, SystemValidationError
from app.services import service_usage
from app.schemas.analysis_model import ExperimentConfig, ModelConfig
from app.schemas.common_enums import ExperimentStatus, JobType, LLMRunType, SourceType
from app.schemas.llm.experiment_config_schema import ExperimentConfigOutput
from app.services import service_jobs


# --- Internal utilities -------------------------------------------------------


def _get_default_models(task_type: str) -> List[ModelConfig]:
    """
    Default model set if config.models is empty.
    """
    if task_type == "regression":
        return [ModelConfig(name="linear_regression")]
    # classification
    return [ModelConfig(name="logistic_regression")]


def _build_estimator(task_type: str, config: ModelConfig):
    """
    Convert (task_type, model name) to a sklearn estimator instance.
    """
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.linear_model import LinearRegression, LogisticRegression

    name = config.name
    params = config.params or {}

    if task_type == "regression":
        if name == "linear_regression":
            return LinearRegression(**params)
        if name == "random_forest_regressor":
            return RandomForestRegressor(**params)
        return LinearRegression(**params)

    # classification
    if name == "logistic_regression":
        default = {"max_iter": 1000}
        default.update(params)
        return LogisticRegression(**default)
    if name == "random_forest_classifier":
        return RandomForestClassifier(**params)
    return LogisticRegression(max_iter=1000, **params)


def _sanitize_metrics(raw: dict) -> dict:
    """
    Convert NaN/inf into None so that it can be safely stored in JSONB.
    """
    cleaned: dict = {}
    for k, v in raw.items():
        if isinstance(v, float):
            if np.isnan(v) or np.isinf(v):
                cleaned[k] = None
            else:
                cleaned[k] = float(v)
        else:
            cleaned[k] = v
    return cleaned


# --- Public: Experiment create & run -----------------------------------------


def create_experiment(
    db: Session,
    *,
    session: models.AnalysisSession,
    processed_dataset: models.ProcessedDataset,
    current_user: models.User,
    config: ExperimentConfig,
    name: str | None = None,
    description: str | None = None,
) -> models.Experiment:
    """
    Create an Experiment record (does not run training yet).
    """
    exp_name = name or f"Experiment for session {session.id}"

    exp = models.Experiment(
        session_id=session.id,
        processed_dataset_id=processed_dataset.id,
        name=exp_name,
        description=description,
        target_column=config.target_column,
        task_type=config.task_type,
        status=ExperimentStatus.created.value,
        config_json=config.model_dump(),
        created_by=current_user.id,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return exp


def run_experiment(
    db: Session,
    *,
    experiment: models.Experiment,
) -> None:
    """
    Run training/evaluation and store ModelRun records.
    """
    from sklearn.metrics import (
        accuracy_score,
        f1_score,
        mean_absolute_error,
        mean_squared_error,
        r2_score,
    )
    from sklearn.model_selection import train_test_split

    # Update Experiment status: running
    experiment.status = ExperimentStatus.running.value
    db.commit()

    # Restore config (Pydantic v2-safe)
    config = ExperimentConfig.model_validate(experiment.config_json)

    # Load features dataset
    processed = (
        db.query(models.ProcessedDataset)
        .filter(models.ProcessedDataset.id == experiment.processed_dataset_id)
        .one()
    )
    buf = download_fileobj(processed.path)
    df = pd.read_csv(buf)

    if config.target_column not in df.columns:
        experiment.status = ExperimentStatus.failed.value
        db.commit()
        raise ValueError(f"target_column '{config.target_column}' not found.")

    # Build X, y
    y = df[config.target_column]
    drop_cols = set(config.drop_columns + [config.target_column])
    feature_cols = [c for c in df.columns if c not in drop_cols]
    X = df[feature_cols]

    # Split
    X_train, X_valid, y_train, y_valid = train_test_split(
        X,
        y,
        test_size=config.test_size,
        random_state=config.random_state,
    )

    # Model list fallback
    model_list = config.models or _get_default_models(config.task_type)

    for model_cfg in model_list:
        est = _build_estimator(config.task_type, model_cfg)

        try:
            est.fit(X_train, y_train)
            y_pred = est.predict(X_valid)

            if config.task_type == "regression":
                mae = mean_absolute_error(y_valid, y_pred)
                rmse = np.sqrt(mean_squared_error(y_valid, y_pred))
                r2 = r2_score(y_valid, y_pred)

                raw_metrics = {
                    "mae": float(mae),
                    "rmse": float(rmse),
                    "r2": float(r2) if not (np.isnan(r2) or np.isinf(r2)) else None,
                }
                metrics = _sanitize_metrics(raw_metrics)
            else:
                acc = accuracy_score(y_valid, y_pred)
                f1 = f1_score(y_valid, y_pred, average="weighted")

                raw_metrics = {
                    "accuracy": float(acc),
                    "f1": float(f1),
                }
                metrics = _sanitize_metrics(raw_metrics)

            run = models.ModelRun(
                experiment_id=experiment.id,
                model_name=model_cfg.name,
                status=ExperimentStatus.completed.value,
                params_json=model_cfg.params,
                metrics_json=metrics,
                fold_index=None,
            )
        except Exception as exc:  # noqa: BLE001
            run = models.ModelRun(
                experiment_id=experiment.id,
                model_name=model_cfg.name,
                status=ExperimentStatus.failed.value,
                params_json=model_cfg.params,
                metrics_json={"error": str(exc)},
                fold_index=None,
            )

        db.add(run)

    # Finish
    experiment.status = ExperimentStatus.completed.value
    db.commit()


def enqueue_experiment_job(
    db: Session,
    *,
    experiment: models.Experiment,
    current_user: models.User,
) -> models.Job:
    """
    Create & enqueue experiment job via service_jobs (single source of truth).
    """
    return service_jobs.create_and_enqueue_job(
        db,
        user_id=current_user.id,
        session_id=experiment.session_id,
        job_type=JobType.experiment,
        payload={"experiment_id": experiment.id},
    )


# --- Fetch helpers ------------------------------------------------------------


def get_experiments_for_session(
    db: Session,
    *,
    session_id: int,
) -> list[models.Experiment]:
    return (
        db.query(models.Experiment)
        .filter(models.Experiment.session_id == session_id)
        .order_by(models.Experiment.created_at.desc())
        .all()
    )


def get_experiment_by_id(
    db: Session,
    *,
    experiment_id: int,
) -> models.Experiment | None:
    return (
        db.query(models.Experiment)
        .filter(models.Experiment.id == experiment_id)
        .one_or_none()
    )


# --- LLM-backed experiment draft -> approve -> run --------------------------


def _llm_output_to_experiment_config(output: ExperimentConfigOutput) -> ExperimentConfig:
    """
    Convert ExperimentConfigOutput (LLM schema) to ExperimentConfig (executor schema).

    Fields extracted: target_column, task_type, test_size, random_state, models.
    Fields dropped:   summary, notes, stratify, cv_folds, assumptions, evidence,
                      warnings_ack  (LLM-only metadata, not understood by run_experiment).
    drop_columns defaults to [] — not present in the LLM output schema.
    """
    return ExperimentConfig(
        target_column=output.target_column,
        task_type=output.task_type,
        test_size=output.test_size,
        random_state=output.random_state,
        drop_columns=[],
        models=[ModelConfig(name=m.name, params=m.params) for m in output.models],
    )


def create_llm_experiment_draft(
    db: Session,
    *,
    session_id: int,
    processed_dataset_id: int,
    user_id: UUID,
    name: str | None = None,
    description: str | None = None,
    user_instruction: str | None = None,
) -> models.Experiment:
    """
    Call the LLM to produce a structured experiment config, persist LLMRun and
    Experiment with source=llm, approved_at=None, and return the new record.

    Full raw LLM output is stored in LLMRun.output_json.
    Only the executor-compatible ExperimentConfig.model_dump() is stored in
    Experiment.config_json, keeping it compatible with run_experiment.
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

    # Latest EDA context for column signal (optional)
    eda_result = (
        db.query(models.EdaResult)
        .filter(models.EdaResult.session_id == session_id)
        .order_by(models.EdaResult.created_at.desc())
        .first()
    )

    # Latest approved problem definition for task/target context (optional)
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
        run_type=LLMRunType.experiment_config,
        input_json=input_json,
        schema=ExperimentConfigOutput,
        prompt_version=DEFAULT_LLM_PROMPT_VERSION,
    )

    # Convert to executor-compatible config — wrap ValidationError into a structured app error.
    try:
        llm_output = ExperimentConfigOutput.model_validate(output_json)
    except ValidationError as e:
        raise SystemValidationError(
            "LLM experiment output failed schema validation",
            details={"errors": e.errors()},
        )

    experiment_config = _llm_output_to_experiment_config(llm_output)

    now = datetime.utcnow()

    llm_run = models.LLMRun(
        workspace_id=project.workspace_id,
        project_id=project.id,
        session_id=session_id,
        run_type=LLMRunType.experiment_config.value,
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
    db.flush()  # get llm_run.id before creating Experiment

    exp = models.Experiment(
        session_id=session_id,
        processed_dataset_id=processed_dataset_id,
        name=name or "LLM experiment draft",
        description=description or "LLM-generated experiment configuration.",
        target_column=experiment_config.target_column,
        task_type=experiment_config.task_type,
        status=ExperimentStatus.created.value,
        config_json=experiment_config.model_dump(),
        source=SourceType.llm.value,
        llm_run_id=llm_run.id,
        input_hash=input_hash,
        approved_at=None,
        created_by=user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return exp


def approve_experiment(
    db: Session,
    *,
    experiment_id: int,
) -> models.Experiment:
    """
    Approve an LLM-drafted experiment, enabling it to be run.

    Raises NotFoundError  if the experiment does not exist.
    Raises SystemValidationError if the experiment was not created by the LLM
      (manual experiments are created and run atomically and do not need approval).
    Raises SystemValidationError if the experiment is already approved.
    """
    exp = (
        db.query(models.Experiment)
        .filter(models.Experiment.id == experiment_id)
        .one_or_none()
    )
    if exp is None:
        raise NotFoundError("Experiment not found", details={"experiment_id": experiment_id})

    if exp.source != SourceType.llm.value:
        raise SystemValidationError(
            "Only LLM-drafted experiments require explicit approval",
            details={"experiment_id": experiment_id, "source": exp.source},
        )

    if exp.approved_at is not None:
        raise SystemValidationError(
            "Experiment is already approved",
            details={"experiment_id": experiment_id, "approved_at": str(exp.approved_at)},
        )

    exp.approved_at = datetime.utcnow()
    exp.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(exp)
    return exp


def enqueue_approved_experiment(
    db: Session,
    *,
    experiment_id: int,
    current_user: models.User,
) -> models.Job:
    """
    Enqueue a run job for an approved LLM-drafted experiment.

    Raises NotFoundError  if the experiment does not exist.
    Raises SystemValidationError if the experiment is not LLM-sourced,
      not yet approved, or not in created status.
    """
    exp = (
        db.query(models.Experiment)
        .filter(models.Experiment.id == experiment_id)
        .one_or_none()
    )
    if exp is None:
        raise NotFoundError("Experiment not found", details={"experiment_id": experiment_id})

    if exp.source != SourceType.llm.value:
        raise SystemValidationError(
            "This endpoint is only for LLM-drafted experiments; "
            "use POST /analysis/model/run for manual experiments",
            details={"experiment_id": experiment_id, "source": exp.source},
        )

    if exp.approved_at is None:
        raise SystemValidationError(
            "Experiment must be approved before running",
            details={"experiment_id": experiment_id},
        )

    if exp.status != ExperimentStatus.created.value:
        raise SystemValidationError(
            "Experiment can only be run from created status",
            details={"experiment_id": experiment_id, "current_status": exp.status},
        )

    return enqueue_experiment_job(db, experiment=exp, current_user=current_user)
