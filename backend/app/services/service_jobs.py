# app/services/service_jobs.py
from __future__ import annotations

from typing import Any, Dict, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.db import models
from app.schemas.common_enums import JobStatus, JobType
from app.workers.celery_app import celery_app

# JobType -> Celery task name mapping (single source of truth)
JOB_TYPE_TO_TASK: Dict[JobType, str] = {
    JobType.eda: "run_eda_task",
    JobType.preprocess: "run_preprocess_task",
    JobType.features: "run_feature_task",
    JobType.experiment: "run_experiment_task",
    JobType.report: "run_report_task",
    JobType.ping: "ping",
}


def get_job_by_id(db: Session, *, job_id: UUID) -> Optional[models.Job]:
    return db.query(models.Job).filter(models.Job.id == job_id).one_or_none()


def create_job(
    db: Session,
    *,
    user_id: UUID,
    session_id: Optional[int],
    job_type: JobType,
    payload: Optional[Dict[str, Any]] = None,
) -> models.Job:
    """
    Create Job DB record only.
    - status is always initialized as queued
    - job_type is validated by JobType enum
    """
    job = models.Job(
        user_id=user_id,
        session_id=session_id,
        job_type=job_type.value,          # DB column is string
        status=JobStatus.queued.value,    # DB column is string
        payload_json=payload or {},
        result_json=None,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def enqueue_job(db: Session, *, job: models.Job) -> models.Job:
    """
    Enqueue Celery task corresponding to job.job_type.
    """
    try:
        job_type_enum = JobType(job.job_type)  # validate DB value
    except ValueError as e:
        raise ValueError(f"Invalid job_type stored in DB: {job.job_type}") from e

    task_name = JOB_TYPE_TO_TASK.get(job_type_enum)
    if task_name is None:
        raise ValueError(f"No celery task mapped for job_type={job_type_enum.value}")

    celery_app.send_task(
        task_name,
        args=[str(job.id)],
        task_id=str(job.id),
    )
    return job


def create_and_enqueue_job(
    db: Session,
    *,
    user_id: UUID,
    session_id: Optional[int],
    job_type: JobType,
    payload: Optional[Dict[str, Any]] = None,
) -> models.Job:
    """
    Convenience function used by API/services.
    """
    job = create_job(
        db,
        user_id=user_id,
        session_id=session_id,
        job_type=job_type,
        payload=payload,
    )
    enqueue_job(db, job=job)
    return job
