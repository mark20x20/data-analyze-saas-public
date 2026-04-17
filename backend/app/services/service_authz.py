# app/services/service_authz.py

from __future__ import annotations

from types import SimpleNamespace
from typing import Optional, Tuple, Literal, Any

from sqlalchemy.orm import Session as OrmSession

from app.errors import AuthzError, NotFoundError
from app.db.models import (
    Workspace,
    Project,
    AnalysisSession,
    Dataset,
    PreprocessPlan,
    FeaturePlan,
    Experiment,
    AnalysisReport,
    ProblemDefinition,
    User,
)


def _as_user_like(db: OrmSession, current_user: Any | None, user_id: Any | None) -> Any:
    """
    Accept both calling styles:
      - current_user=<User ORM> (or dict-like)
      - user_id=<uuid>
    and return an object with at least:
      - .id
      - .is_admin (optional)
    """
    if current_user is not None:
        # dict -> object (id/is_admin)
        if isinstance(current_user, dict):
            return SimpleNamespace(
                id=current_user.get("id"),
                is_admin=bool(current_user.get("is_admin", False)),
            )
        # ORM User or any object with .id
        return current_user

    if user_id is None:
        raise AuthzError("Missing user context", details={"reason": "current_user/user_id is required"})

    # If you want strict admin behavior from DB, load the user record.
    # If user_id is not present, treat as NotFound.
    u = db.query(User).filter(User.id == user_id).one_or_none()
    if u is None:
        raise NotFoundError("User not found", details={"user_id": str(user_id)})
    return u


def _is_admin(user_like: Any) -> bool:
    """
    Admin bypass for internal ops.
    """
    return bool(getattr(user_like, "is_admin", False))


# =========================
# Workspace / Project / Session / Dataset
# =========================

def require_workspace_access(
    db: OrmSession,
    workspace_id,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Workspace:
    """
    Ensure user can access the workspace.
    Access is granted if:
      - user is admin, OR
      - workspace.owner_user_id == user.id
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    ws = db.query(Workspace).filter(Workspace.id == workspace_id).one_or_none()
    if ws is None:
        raise NotFoundError("Workspace not found", details={"workspace_id": str(workspace_id)})

    if _is_admin(user):
        return ws

    if ws.owner_user_id != user.id:
        raise AuthzError(
            "You do not have access to this workspace",
            details={"workspace_id": str(workspace_id), "user_id": str(getattr(user, "id", None))},
        )

    return ws


def require_project_access(
    db: OrmSession,
    project_id,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Tuple[Workspace, Project]:
    """
    Ensure user can access the project via workspace ownership.
    Returns (workspace, project).
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    proj = db.query(Project).filter(Project.id == project_id).one_or_none()
    if proj is None:
        raise NotFoundError("Project not found", details={"project_id": str(project_id)})

    ws = require_workspace_access(db=db, workspace_id=proj.workspace_id, current_user=user)
    return ws, proj


def require_session_access(
    db: OrmSession,
    session_id: int,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Tuple[Workspace, Project, AnalysisSession]:
    """
    Ensure user can access an analysis session.
    Returns (workspace, project, session).
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    sess = db.query(AnalysisSession).filter(AnalysisSession.id == session_id).one_or_none()
    if sess is None:
        raise NotFoundError("Session not found", details={"session_id": session_id})

    ws, proj = require_project_access(db=db, project_id=sess.project_id, current_user=user)
    return ws, proj, sess


def require_dataset_access(
    db: OrmSession,
    dataset_id: int,
    session_id: Optional[int] = None,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Tuple[Workspace, Project, Optional[AnalysisSession], Dataset]:
    """
    Ensure user can access a dataset.
    Returns (workspace, project, session_or_none, dataset).
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    ds = db.query(Dataset).filter(Dataset.id == dataset_id).one_or_none()
    if ds is None:
        raise NotFoundError("Dataset not found", details={"dataset_id": dataset_id})

    ws, proj = require_project_access(db=db, project_id=ds.project_id, current_user=user)

    sess: Optional[AnalysisSession] = None
    if session_id is not None:
        if ds.session_id != session_id:
            raise AuthzError(
                "Dataset does not belong to the specified session",
                details={
                    "dataset_id": dataset_id,
                    "dataset_session_id": ds.session_id,
                    "requested_session_id": session_id,
                },
            )

        ws2, proj2, sess = require_session_access(db=db, session_id=session_id, current_user=user)
        if ws2.id != ws.id or proj2.id != proj.id:
            raise AuthzError(
                "Session/project/workspace mismatch for dataset access",
                details={
                    "dataset_id": dataset_id,
                    "session_id": session_id,
                    "dataset_project_id": str(ds.project_id),
                    "session_project_id": str(sess.project_id),
                },
            )

    return ws, proj, sess, ds


# =========================
# Plans / Experiments / Reports
# =========================

PlanType = Literal["preprocess", "feature"]


def require_plan_access(
    db: OrmSession,
    plan_id: int,
    plan_type: PlanType,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Tuple[Workspace, Project, AnalysisSession, object]:
    """
    Ensure user can access a plan (preprocess/feature).
    Returns (workspace, project, session, plan).
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    if plan_type == "preprocess":
        plan = db.query(PreprocessPlan).filter(PreprocessPlan.id == plan_id).one_or_none()
        if plan is None:
            raise NotFoundError("PreprocessPlan not found", details={"plan_id": plan_id})
        ws, proj, sess = require_session_access(db=db, session_id=plan.session_id, current_user=user)
        return ws, proj, sess, plan

    if plan_type == "feature":
        plan = db.query(FeaturePlan).filter(FeaturePlan.id == plan_id).one_or_none()
        if plan is None:
            raise NotFoundError("FeaturePlan not found", details={"plan_id": plan_id})
        ws, proj, sess = require_session_access(db=db, session_id=plan.session_id, current_user=user)
        return ws, proj, sess, plan

    raise NotFoundError("Unknown plan type", details={"plan_type": plan_type})


def require_experiment_access(
    db: OrmSession,
    experiment_id: int,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Tuple[Workspace, Project, AnalysisSession, Experiment]:
    """
    Ensure user can access an experiment.
    Returns (workspace, project, session, experiment).
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    exp = db.query(Experiment).filter(Experiment.id == experiment_id).one_or_none()
    if exp is None:
        raise NotFoundError("Experiment not found", details={"experiment_id": experiment_id})

    ws, proj, sess = require_session_access(db=db, session_id=exp.session_id, current_user=user)
    return ws, proj, sess, exp


def require_problem_access(
    db: OrmSession,
    problem_id: int,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Tuple[Workspace, Project, AnalysisSession, ProblemDefinition]:
    """
    Ensure user can access a ProblemDefinition via session ownership.
    Returns (workspace, project, session, problem).
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    problem = db.query(ProblemDefinition).filter(ProblemDefinition.id == problem_id).one_or_none()
    if problem is None:
        raise NotFoundError("ProblemDefinition not found", details={"problem_id": problem_id})

    ws, proj, sess = require_session_access(db=db, session_id=problem.session_id, current_user=user)
    return ws, proj, sess, problem


def require_report_access(
    db: OrmSession,
    report_id: int,
    current_user: Any | None = None,
    user_id: Any | None = None,
) -> Tuple[Workspace, Project, AnalysisSession, Experiment, AnalysisReport]:
    """
    Ensure user can access an analysis report.
    Returns (workspace, project, session, experiment, report).
    """
    user = _as_user_like(db, current_user=current_user, user_id=user_id)

    rpt = db.query(AnalysisReport).filter(AnalysisReport.id == report_id).one_or_none()
    if rpt is None:
        raise NotFoundError("AnalysisReport not found", details={"report_id": report_id})

    ws, proj, sess, exp = require_experiment_access(db=db, experiment_id=rpt.experiment_id, current_user=user)
    return ws, proj, sess, exp, rpt