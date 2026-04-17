# app/schemas/jobs.py
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common_enums import JobStatus, JobType


class JobRead(BaseModel):
    id: UUID
    user_id: UUID
    session_id: Optional[int] = None

    # ✅ Enum にすることで /docs が候補リストになる
    job_type: JobType = Field(
        ...,
        description="Job type identifier.",
    )

    status: JobStatus

    payload_json: Optional[Dict[str, Any]] = None
    result_json: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

