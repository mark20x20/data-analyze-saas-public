# app/schemas/datasets.py

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DatasetBase(BaseModel):
    """Shared fields for Dataset."""
    project_id: UUID
    session_id: int | None = None


class DatasetCreate(DatasetBase):
    """
    今後 API からメタ情報だけを受け取る場合に使う想定。
    今回の /datasets/upload では Form から受け取っているので
    直接は使っていませんが、残しておきます。
    """
    pass


class DatasetRead(BaseModel):
    """Dataset object returned from API."""

    id: int
    project_id: UUID
    session_id: int | None = None

    original_filename: str
    s3_key: str
    num_rows: int
    num_columns: int

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
