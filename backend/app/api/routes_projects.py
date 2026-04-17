# app/api/routes_projects.py

from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.db import models
from app.schemas.projects import ProjectCreate, ProjectRead
from app.services.service_authz import require_project_access

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("/", response_model=List[ProjectRead])
def list_projects(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> List[ProjectRead]:
    """
    List projects that belong to the current user's workspaces.
    Current rule: return projects where workspace.owner_user_id == current_user.id.
    """
    projects = (
        db.query(models.Project)
        .join(models.Workspace, models.Project.workspace_id == models.Workspace.id)
        .filter(models.Workspace.owner_user_id == current_user.id)
        .order_by(models.Project.created_at.desc())
        .all()
    )
    return projects


@router.post("/", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    project_in: ProjectCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> ProjectRead:
    """
    Create a new project for the current user.

    Flow:
    - Fetch the current user's workspace (owner scope)
    - If not found, create a workspace (safety net)
    - Create a project under that workspace
    """
    # 1) Get the user's workspace
    workspace = (
        db.query(models.Workspace)
        .filter(models.Workspace.owner_user_id == current_user.id)
        .first()
    )

    # 2) Create one if missing (safety net)
    if workspace is None:
        workspace = models.Workspace(
            name=f"{current_user.name or current_user.email}'s Workspace",
            owner_user_id=current_user.id,
        )
        db.add(workspace)
        db.commit()
        db.refresh(workspace)

    # 3) Create the project
    db_project = models.Project(
        name=project_in.name,
        description=project_in.description,
        workspace_id=workspace.id,
        created_by=current_user.id,
    )
    db.add(db_project)
    db.commit()
    db.refresh(db_project)

    return db_project


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> ProjectRead:
    """
    Get a single project by ID.

    Authorization is enforced via service_authz:
    workspace -> project must be accessible by current_user.
    """
    _ws, project = require_project_access(db, project_id=project_id, current_user=current_user)
    return project
