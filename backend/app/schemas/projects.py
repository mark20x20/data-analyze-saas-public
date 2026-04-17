from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ProjectBase(BaseModel):
    """Common fields for project objects."""

    name: str
    description: str | None = None


class ProjectCreate(ProjectBase):
    """Payload for creating a new project."""

    # Workspace は今後拡張用。
    # 「ログイン中ユーザーのデフォルト workspace に紐づける」実装でもOK。
    workspace_id: UUID | None = None


class ProjectRead(ProjectBase):
    """Project object returned from API."""

    id: UUID
    workspace_id: UUID
    created_by: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
