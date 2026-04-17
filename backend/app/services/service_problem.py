# app/services/service_problem.py

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.constants import DEFAULT_LLM_MODEL, DEFAULT_LLM_PROMPT_VERSION
from app.core.llm_client import run_llm
from app.db import models
from app.errors import NotFoundError, SystemValidationError
from app.services import service_usage
from app.schemas.common_enums import LLMRunType, ProblemStatus
from app.schemas.llm.problem_definition_schema import ProblemDefinitionOutput


def create_problem_draft(
    db: Session,
    *,
    session_id: int,
    dataset_id: int,
    user_id: UUID,
    user_instruction: Optional[str] = None,
) -> models.ProblemDefinition:
    """
    Call the LLM to produce a structured problem draft, persist LLMRun and
    ProblemDefinition with status=draft, and return the new record.

    Raises NotFoundError if session, dataset, or project do not exist.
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

    # Load latest EDA context for this session — may be None if EDA has not run yet.
    eda_result = (
        db.query(models.EdaResult)
        .filter(models.EdaResult.session_id == session_id)
        .order_by(models.EdaResult.created_at.desc())
        .first()
    )

    input_json: Dict[str, Any] = {
        "session_id": session_id,
        "dataset_id": dataset_id,
        "dataset_filename": dataset.original_filename,
        "num_rows": dataset.num_rows,
        "num_columns": dataset.num_columns,
        "eda_context": eda_result.context_json if eda_result else None,
    }
    if user_instruction:
        input_json["user_instruction"] = user_instruction

    output_json, usage, input_hash = run_llm(
        run_type=LLMRunType.problem,
        input_json=input_json,
        schema=ProblemDefinitionOutput,
        prompt_version=DEFAULT_LLM_PROMPT_VERSION,
    )

    now = datetime.utcnow()

    llm_run = models.LLMRun(
        workspace_id=project.workspace_id,
        project_id=project.id,
        session_id=session_id,
        run_type=LLMRunType.problem.value,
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
    db.flush()  # get llm_run.id before creating ProblemDefinition

    task_type = output_json.get("task_type", "")
    target_col = (output_json.get("target") or {}).get("column", "")
    problem_text = f"{task_type} task targeting '{target_col}'"

    problem = models.ProblemDefinition(
        session_id=session_id,
        dataset_id=dataset_id,
        created_by=user_id,
        status=ProblemStatus.draft.value,
        problem_text=problem_text,
        problem_json=output_json,
        llm_run_id=llm_run.id,
        input_hash=input_hash,
        created_at=now,
        updated_at=now,
    )
    db.add(problem)
    db.commit()
    db.refresh(problem)
    return problem


def approve_problem(
    db: Session,
    *,
    problem_id: int,
) -> models.ProblemDefinition:
    """
    Transition a ProblemDefinition from draft to approved.

    Raises NotFoundError if the record does not exist.
    Raises SystemValidationError if the record is not in draft status.
    """
    problem = (
        db.query(models.ProblemDefinition)
        .filter(models.ProblemDefinition.id == problem_id)
        .one_or_none()
    )
    if problem is None:
        raise NotFoundError("ProblemDefinition not found", details={"problem_id": problem_id})

    if problem.status != ProblemStatus.draft.value:
        raise SystemValidationError(
            "Problem can only be approved from draft status",
            details={"current_status": problem.status, "problem_id": problem_id},
        )

    problem.status = ProblemStatus.approved.value
    problem.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(problem)
    return problem


def get_latest_problem(
    db: Session,
    *,
    session_id: int,
) -> Optional[models.ProblemDefinition]:
    """
    Return the most recently created ProblemDefinition for a session, or None.
    """
    return (
        db.query(models.ProblemDefinition)
        .filter(models.ProblemDefinition.session_id == session_id)
        .order_by(models.ProblemDefinition.created_at.desc())
        .first()
    )
