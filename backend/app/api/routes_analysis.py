# app/api/routes_analysis.py

from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.schemas.jobs import JobRead

from app.schemas.analysis_eda import EdaResultRead, EdaRunRequest
from app.schemas.analysis_preprocess import (
    ApplyPreprocessRequest,
    PreprocessPlanCreateRequest,
    PreprocessPlanRead,
)
from app.schemas.analysis_features import (
    ApplyFeatureRequest,
    FeaturePlanCreateRequest,
    FeaturePlanRead,
)
from app.schemas.analysis_report import GenerateReportRequest, GenerateReportDraftRequest, AnalysisReportRead
from app.schemas.analysis_model import RunExperimentRequest, ExperimentRead, ExperimentDraftRequest
from app.schemas.analysis_problem import ProblemDraftRequest, ProblemRead

from app.db import models
from app.errors import NotFoundError
from app.services.service_authz import require_dataset_access, require_project_access, require_session_access, require_experiment_access, require_plan_access, require_problem_access
from app.services.service_eda import enqueue_eda_job, get_latest_eda_result

from app.services import service_preprocess
from app.services import service_features
from app.services import service_modeling
from app.services import service_report
from app.services import service_problem

router = APIRouter(prefix="/analysis", tags=["analysis"])


def _uid(user: Any) -> Any:
    """
    Extract user id in a tolerant way.
    - If get_current_user returns dict: {"id": ...}
    - If it returns ORM/Pydantic object: user.id
    """
    if isinstance(user, dict):
        return user.get("id")
    return getattr(user, "id", None)


# -------------------------
# Problem
# -------------------------
@router.post("/problem/draft", response_model=ProblemRead)
def create_problem_draft(
    request: ProblemDraftRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, session_id=request.session_id, current_user=user)
    require_dataset_access(db=db, dataset_id=request.dataset_id, session_id=request.session_id, current_user=user)

    return service_problem.create_problem_draft(
        db=db,
        session_id=request.session_id,
        dataset_id=request.dataset_id,
        user_id=_uid(user),
        user_instruction=request.user_instruction,
    )


@router.post("/problem/{problem_id}/approve", response_model=ProblemRead)
def approve_problem(
    problem_id: int,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_problem_access(db=db, problem_id=problem_id, current_user=user)
    return service_problem.approve_problem(db=db, problem_id=problem_id)


@router.get("/problem/latest", response_model=Optional[ProblemRead])
def latest_problem(
    session_id: int = Query(..., description="Analysis session id"),
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, session_id=session_id, current_user=user)
    return service_problem.get_latest_problem(db=db, session_id=session_id)


# -------------------------
# EDA
# -------------------------
@router.post("/eda/run", response_model=JobRead)
def run_eda(
    request: EdaRunRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    # dataset access check
    require_dataset_access(db=db, current_user=user, dataset_id=request.dataset_id)

    job = enqueue_eda_job(
        db=db,
        user_id=_uid(user),
        dataset_id=request.dataset_id,
        session_id=request.session_id,
    )
    return job


@router.get("/eda/latest", response_model=Optional[EdaResultRead])
def latest_eda(
    session_id: int = Query(..., description="Analysis session id"),
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    # NOTE:
    # session_id ベースで結果取得する設計なので、必要ならここで
    # session -> dataset を辿って require_dataset_access 相当の検証を追加してください。
    return get_latest_eda_result(db=db, session_id=session_id)


# -------------------------
# Preprocess
# -------------------------
@router.post("/preprocess/plan", response_model=PreprocessPlanRead)
def create_preprocess_plan(
    request: PreprocessPlanCreateRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, current_user=user, session_id=request.session_id)
    require_dataset_access(db=db, current_user=user, dataset_id=request.dataset_id, session_id=request.session_id)

    return service_preprocess.create_plan(
        db=db,
        user_id=_uid(user),
        session_id=request.session_id,
        dataset_id=request.dataset_id,
        name=request.name,
        description=request.description,
        user_instruction=request.user_instruction,
    )


@router.get("/preprocess/plans", response_model=list[PreprocessPlanRead])
def list_preprocess_plans(
    session_id: int = Query(..., description="Analysis session id"),
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, current_user=user, session_id=session_id)

    return service_preprocess.list_preprocess_plans(
        db=db,
        session_id=session_id,
    )


@router.post("/preprocess/draft", response_model=PreprocessPlanRead)
def create_llm_preprocess_draft(
    request: PreprocessPlanCreateRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, session_id=request.session_id, current_user=user)
    require_dataset_access(db=db, dataset_id=request.dataset_id, session_id=request.session_id, current_user=user)

    return service_preprocess.create_llm_preprocess_draft(
        db=db,
        user_id=_uid(user),
        session_id=request.session_id,
        dataset_id=request.dataset_id,
        name=request.name,
        description=request.description,
        user_instruction=request.user_instruction,
    )


@router.post("/preprocess/{plan_id}/approve", response_model=PreprocessPlanRead)
def approve_preprocess_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_plan_access(db=db, plan_id=plan_id, plan_type="preprocess", current_user=user)
    return service_preprocess.approve_preprocess_plan(db=db, plan_id=plan_id)


@router.post("/preprocess/apply", response_model=JobRead)
def apply_preprocess(
    request: ApplyPreprocessRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    _, _, sess, _ = require_plan_access(
        db=db, plan_id=request.plan_id, plan_type="preprocess", current_user=user
    )

    job = service_preprocess.enqueue_preprocess_job(
        db=db,
        session_id=sess.id,
        plan_id=request.plan_id,
        user_id=user.id,
    )
    return job


# -------------------------
# Features
# -------------------------
@router.post("/features/plan", response_model=FeaturePlanRead)
def create_feature_plan(
    request: FeaturePlanCreateRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, session_id=request.session_id, current_user=user)

    return service_features.create_rule_based_feature_plan(
        db=db,
        user_id=_uid(user),
        session_id=request.session_id,
        processed_dataset_id=request.processed_dataset_id,
        name=request.name,
        description=request.description,
    )


@router.get("/features/plans", response_model=list[FeaturePlanRead])
def list_feature_plans(
    session_id: int = Query(..., description="Analysis session id"),
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, session_id=session_id, current_user=user)

    return service_features.list_feature_plans(
        db=db,
        session_id=session_id,
    )


@router.post("/features/draft", response_model=FeaturePlanRead)
def create_llm_feature_draft(
    request: FeaturePlanCreateRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, session_id=request.session_id, current_user=user)

    return service_features.create_llm_feature_draft(
        db=db,
        user_id=_uid(user),
        session_id=request.session_id,
        processed_dataset_id=request.processed_dataset_id,
        name=request.name,
        description=request.description,
        user_instruction=request.user_instruction,
    )


@router.post("/features/{plan_id}/approve", response_model=FeaturePlanRead)
def approve_feature_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_plan_access(db=db, plan_id=plan_id, plan_type="feature", current_user=user)
    return service_features.approve_feature_plan(db=db, plan_id=plan_id)


@router.post("/features/apply", response_model=JobRead)
def apply_features(
    request: ApplyFeatureRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    _, _, sess, _ = require_plan_access(
        db=db, plan_id=request.plan_id, plan_type="feature", current_user=user
    )

    job = service_features.enqueue_feature_job(
        db=db,
        session_id=sess.id,
        plan_id=request.plan_id,
        user_id=user.id,
    )
    return job


# -------------------------
# Modeling
# -------------------------
@router.post("/model/run", response_model=JobRead)
def run_experiment(
    request: RunExperimentRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    _, _, session = require_session_access(
        db=db, session_id=request.session_id, current_user=user
    )

    processed_dataset = (
        db.query(models.ProcessedDataset)
        .filter(models.ProcessedDataset.id == request.processed_dataset_id)
        .one_or_none()
    )
    if processed_dataset is None:
        raise NotFoundError(
            "ProcessedDataset not found",
            details={"processed_dataset_id": request.processed_dataset_id},
        )

    if processed_dataset.session_id != request.session_id:
        raise NotFoundError(
            "ProcessedDataset does not belong to the specified session",
            details={
                "processed_dataset_id": request.processed_dataset_id,
                "expected_session_id": request.session_id,
                "actual_session_id": processed_dataset.session_id,
            },
        )

    exp = service_modeling.create_experiment(
        db,
        session=session,
        processed_dataset=processed_dataset,
        current_user=user,
        config=request.config,
        name=request.name,
        description=request.description,
    )

    job = service_modeling.enqueue_experiment_job(db, experiment=exp, current_user=user)
    return job


@router.post("/model/draft", response_model=ExperimentRead)
def create_llm_experiment_draft(
    request: ExperimentDraftRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_session_access(db=db, session_id=request.session_id, current_user=user)

    return service_modeling.create_llm_experiment_draft(
        db=db,
        session_id=request.session_id,
        processed_dataset_id=request.processed_dataset_id,
        user_id=_uid(user),
        name=request.name,
        description=request.description,
        user_instruction=request.user_instruction,
    )


@router.post("/model/{experiment_id}/approve", response_model=ExperimentRead)
def approve_experiment(
    experiment_id: int,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_experiment_access(db=db, experiment_id=experiment_id, current_user=user)
    return service_modeling.approve_experiment(db=db, experiment_id=experiment_id)


@router.post("/model/{experiment_id}/run", response_model=JobRead)
def run_approved_experiment(
    experiment_id: int,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_experiment_access(db=db, experiment_id=experiment_id, current_user=user)
    return service_modeling.enqueue_approved_experiment(
        db=db,
        experiment_id=experiment_id,
        current_user=user,
    )


@router.get("/model/experiments", response_model=list[ExperimentRead])
def list_experiments(
    session_id: int = Query(..., description="Analysis session id"),
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    return service_modeling.get_experiments_for_session(db=db, session_id=session_id)


@router.get("/model/experiments/{experiment_id}", response_model=ExperimentRead)
def get_experiment(
    experiment_id: int,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    exp = service_modeling.get_experiment_by_id(db=db, experiment_id=experiment_id)
    if exp is None:
        raise NotFoundError("Experiment not found", details={"experiment_id": experiment_id})
    return exp


# -------------------------
# Report
# -------------------------
@router.post("/report/generate", response_model=JobRead)
def generate_report(
    request: GenerateReportRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    _, _, _, experiment = require_experiment_access(
        db=db, experiment_id=request.experiment_id, current_user=user
    )

    job = service_report.enqueue_report_job(
        db=db,
        experiment=experiment,
        mode=request.mode,
        lang=request.lang,
        current_user=user,
    )
    return job


@router.post("/report/draft", response_model=AnalysisReportRead)
def generate_report_draft(
    request: GenerateReportDraftRequest,
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    _, _, _, experiment = require_experiment_access(
        db=db, experiment_id=request.experiment_id, current_user=user
    )

    return service_report.generate_llm_report(
        db=db,
        experiment=experiment,
        mode=request.mode,
        lang=request.lang,
        current_user=user,
        user_instruction=request.user_instruction,
    )


@router.get("/report/latest", response_model=Optional[AnalysisReportRead])
def latest_report(
    experiment_id: int = Query(..., description="Experiment id"),
    db: Session = Depends(get_db),
    user: Any = Depends(get_current_user),
):
    require_experiment_access(db=db, experiment_id=experiment_id, current_user=user)
    return service_report.get_latest_report_for_experiment(db=db, experiment_id=experiment_id)