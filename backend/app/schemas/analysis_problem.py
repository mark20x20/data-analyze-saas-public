# app/schemas/analysis_problem.py

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ProblemDraftRequest(BaseModel):
    """
    Request body for creating an LLM-backed problem draft.

    session_id: the analysis session to associate the draft with
    dataset_id: the dataset to use as context for the LLM
    user_instruction: optional free-text hint to guide the LLM
    """

    session_id: int
    dataset_id: int
    user_instruction: Optional[str] = None


class ProblemRead(BaseModel):
    """
    API response schema for a ProblemDefinition record.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    dataset_id: int
    created_by: UUID
    status: str
    problem_text: str
    problem_json: Optional[Dict[str, Any]] = None
    llm_run_id: Optional[UUID] = None
    input_hash: Optional[str] = None
    created_at: datetime
    updated_at: datetime
