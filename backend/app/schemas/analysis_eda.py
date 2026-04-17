# app/schemas/analysis_eda.py

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel


class EdaRunRequest(BaseModel):
    """
    Request body for starting an EDA job.

    `session_id` is optional:
    - If omitted, the server can create (or reuse) a session bound to the dataset.
      (Actual behavior depends on your route/service implementation.)
    """

    dataset_id: int
    session_id: Optional[int] = None


class EdaResultRead(BaseModel):
    id: int
    session_id: int
    dataset_id: int
    summary_json: Dict[str, Any]
    stats_json: Dict[str, Any]
    context_json: Dict[str, Any]
    created_at: datetime