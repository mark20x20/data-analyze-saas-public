# app/api/routes_jobs.py
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.db import models
from app.schemas.common_enums import JobType
from app.schemas.jobs import JobRead
from app.services.service_jobs import create_and_enqueue_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/", response_model=list[JobRead])
def list_jobs(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    jobs = (
        db.query(models.Job)
        .filter(models.Job.user_id == current_user.id)
        .order_by(models.Job.created_at.desc())
        .all()
    )
    return jobs


@router.get("/{job_id}", response_model=JobRead)
def get_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    job = (
        db.query(models.Job)
        .filter(models.Job.id == job_id, models.Job.user_id == current_user.id)
        .one_or_none()
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    return job


# 🔧 開発用のダミーエンドポイント
@router.post("/ping", response_model=JobRead, status_code=status.HTTP_201_CREATED)
def create_ping_job(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    job = create_and_enqueue_job(
        db,
        user_id=current_user.id,
        session_id=None,
        job_type=JobType.ping,
        payload={"message": "test ping"},
    )
    return job
