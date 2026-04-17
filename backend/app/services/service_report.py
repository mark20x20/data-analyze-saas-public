# app/services/service_report.py

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.constants import DEFAULT_LLM_MODEL, DEFAULT_LLM_PROMPT_VERSION
from app.core.llm_client import run_llm
from app.db import models
from app.errors import SystemValidationError
from app.services import service_usage
from app.schemas.analysis_report import ReportSection
from app.schemas.common_enums import JobType, LLMRunType, ReportStatus, SourceType
from app.schemas.llm.analysis_report_schema import AnalysisReportOutput
from app.services import service_jobs


def _build_context_for_experiment(
    db: Session,
    *,
    experiment: models.Experiment,
) -> Dict[str, Any]:
    """
    Build a compact context for report generation.

    Includes experiment metadata and a summary of all ModelRuns for the experiment.
    Used by both the rule-based and LLM-backed report generation paths.
    """
    model_runs = (
        db.query(models.ModelRun)
        .filter(models.ModelRun.experiment_id == experiment.id)
        .order_by(models.ModelRun.created_at.asc())
        .all()
    )

    runs_summary = [
        {
            "model_name": r.model_name,
            "status": r.status,
            "metrics": r.metrics_json,
        }
        for r in model_runs
    ]

    context: Dict[str, Any] = {
        "experiment": {
            "id": experiment.id,
            "name": experiment.name,
            "description": experiment.description,
            "task_type": experiment.task_type,
            "target_column": experiment.target_column,
        },
        "model_runs": runs_summary,
    }
    return context


def _build_default_sections(
    context: Dict[str, Any],
    *,
    lang: str,
) -> List[ReportSection]:
    """
    Build a basic rule-based report without LLM.
    """
    exp = context["experiment"]
    runs = context["model_runs"]

    if lang == "en":
        title = f"Modeling Report for Experiment {exp['id']}"
        overview_body = (
            f"Task type: {exp['task_type']}\n"
            f"Target column: {exp['target_column']}\n\n"
            f"Number of model runs: {len(runs)}"
        )
    else:
        title = f"実験 {exp['id']} のモデリングレポート"
        overview_body = (
            f"タスク種別: {exp['task_type']}\n"
            f"目的変数: {exp['target_column']}\n\n"
            f"実行したモデル数: {len(runs)} 件"
        )

    sections: List[ReportSection] = [
        ReportSection(type="overview", title=title, body=overview_body),
    ]

    if runs:
        if lang == "en":
            lines = [
                f"- {r['model_name']} (status: {r['status']}, metrics: {r['metrics']})"
                for r in runs
            ]
            sections.append(
                ReportSection(
                    type="model_results",
                    title="Model results",
                    body="\n".join(lines),
                )
            )
        else:
            lines = [
                f"- {r['model_name']} (ステータス: {r['status']}, 指標: {r['metrics']})"
                for r in runs
            ]
            sections.append(
                ReportSection(
                    type="model_results",
                    title="モデル別の結果",
                    body="\n".join(lines),
                )
            )

    return sections


def generate_analysis_report(
    db: Session,
    *,
    experiment: models.Experiment,
    mode: str,
    lang: str,
    current_user: models.User,
) -> models.AnalysisReport:
    """
    Generate a rule-based report for an Experiment and persist it as AnalysisReport.

    Sets status=completed and source=rule_based. For the LLM-backed path see generate_llm_report.
    """
    context = _build_context_for_experiment(db, experiment=experiment)
    sections = _build_default_sections(context, lang=lang)

    if lang == "en":
        title = f"Analysis report for experiment {experiment.id}"
        summary = "This is an automatically generated modeling report (rule-based, no LLM)."
    else:
        title = f"実験 {experiment.id} に対する分析レポート"
        summary = "このレポートはモデリング結果をもとに自動生成された概要レポートです（LLM未使用）。"

    content_json: Dict[str, Any] = {
        "context": context,
        "sections": [s.model_dump() for s in sections],
    }

    report = models.AnalysisReport(
        experiment_id=experiment.id,
        mode=mode,
        lang=lang,
        title=title,
        summary=summary,
        content_json=content_json,
        created_by=current_user.id,
    )

    report.status = ReportStatus.completed.value
    report.source = SourceType.rule_based.value

    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def _llm_output_to_content_json(
    output: AnalysisReportOutput,
    context: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Translate a validated AnalysisReportOutput into the backward-compatible
    content_json shape used by both the rule-based path and GET /report/latest.

    Shape: {"context": ..., "sections": [{"type": ..., "title": ..., "body": ...}, ...]}

    Each populated Optional[ReportSection] in the LLM output is mapped to a
    section dict using the field name as "type".  The LLM-only metadata
    (assumptions, evidence, warnings_ack, detail_level, session_id, experiment_id)
    is NOT included here — it lives in report_json instead.
    Bullets from LLM ReportSection are intentionally omitted from content_json
    to stay compatible with the rule-based section shape.
    """
    sections: List[Dict[str, Any]] = []

    # Fixed ordering: overview first, then named optionals, then extra_sections.
    sections.append({
        "type": "overview",
        "title": output.overview.title,
        "body": output.overview.body,
    })

    for field_name in (
        "data_quality",
        "model_performance",
        "feature_insights",
        "limitations",
        "next_actions",
    ):
        section = getattr(output, field_name, None)
        if section is not None:
            sections.append({
                "type": field_name,
                "title": section.title,
                "body": section.body,
            })

    for key, section in output.extra_sections.items():
        sections.append({
            "type": key,
            "title": section.title,
            "body": section.body,
        })

    return {
        "context": context,
        "sections": sections,
    }


def generate_llm_report(
    db: Session,
    *,
    experiment: models.Experiment,
    mode: str,
    lang: str,
    current_user: models.User,
    user_instruction: Optional[str] = None,
) -> models.AnalysisReport:
    """
    Generate an LLM-backed report for an Experiment and persist it as AnalysisReport.

    - Calls the LLM synchronously (same pattern as other draft routes).
    - Persists LLMRun for full traceability.
    - Stores validated LLM output in report_json.
    - Stores backward-compatible translated content in content_json.
    - Sets source="llm", status="completed".
    - No DB migration required: all columns already exist in analysis_reports.
    """
    # Build input context (inline, same as rule-based path)
    context = _build_context_for_experiment(db, experiment=experiment)

    # Optionally enrich with latest EDA context
    eda_result = (
        db.query(models.EdaResult)
        .filter(models.EdaResult.session_id == experiment.session_id)
        .order_by(models.EdaResult.created_at.desc())
        .first()
    )

    # Optionally enrich with latest approved problem definition
    problem = (
        db.query(models.ProblemDefinition)
        .filter(
            models.ProblemDefinition.session_id == experiment.session_id,
            models.ProblemDefinition.status == "approved",
        )
        .order_by(models.ProblemDefinition.created_at.desc())
        .first()
    )

    # Resolve project for LLMRun workspace_id
    session = (
        db.query(models.AnalysisSession)
        .filter(models.AnalysisSession.id == experiment.session_id)
        .one()
    )
    project = (
        db.query(models.Project)
        .filter(models.Project.id == session.project_id)
        .one()
    )

    service_usage.check_workspace_llm_limit(db, workspace_id=project.workspace_id)

    input_json: Dict[str, Any] = {
        "experiment_id": experiment.id,
        "session_id": experiment.session_id,
        "mode": mode,
        "lang": lang,
        "context": context,
        "eda_context": eda_result.context_json if eda_result else None,
        "problem_json": problem.problem_json if problem else None,
    }
    if user_instruction:
        input_json["user_instruction"] = user_instruction

    output_json, usage, input_hash = run_llm(
        run_type=LLMRunType.report,
        input_json=input_json,
        schema=AnalysisReportOutput,
        prompt_version=DEFAULT_LLM_PROMPT_VERSION,
    )

    try:
        llm_output = AnalysisReportOutput.model_validate(output_json)
    except ValidationError as e:
        raise SystemValidationError(
            "LLM report output failed schema validation",
            details={"errors": e.errors()},
        )

    now = datetime.utcnow()

    llm_run = models.LLMRun(
        workspace_id=project.workspace_id,
        project_id=project.id,
        session_id=experiment.session_id,
        run_type=LLMRunType.report.value,
        model_name=usage.get("model_name", DEFAULT_LLM_MODEL),
        prompt_version=DEFAULT_LLM_PROMPT_VERSION,
        input_hash=input_hash,
        input_json=input_json,
        output_json=output_json,
        validation_status="ok",
        tokens_in=usage.get("tokens_in"),
        tokens_out=usage.get("tokens_out"),
        cost_usd=str(usage["cost_usd"]) if usage.get("cost_usd") is not None else None,
        latency_ms=usage.get("latency_ms"),
        created_at=now,
    )
    db.add(llm_run)
    db.flush()  # get llm_run.id before creating AnalysisReport

    content_json = _llm_output_to_content_json(llm_output, context)

    report = models.AnalysisReport(
        experiment_id=experiment.id,
        mode=mode,
        lang=lang,
        title=llm_output.overview.title,
        summary=llm_output.overview.body[:500] if llm_output.overview.body else None,
        content_json=content_json,
        report_json=output_json,
        status=ReportStatus.completed.value,
        source=SourceType.llm.value,
        llm_run_id=llm_run.id,
        input_hash=input_hash,
        updated_at=now,
        created_by=current_user.id,
        created_at=now,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def enqueue_report_job(
    db: Session,
    *,
    experiment: models.Experiment,
    mode: str,
    lang: str,
    current_user: models.User,
) -> models.Job:
    """
    Create & enqueue a report job via service_jobs (single source of truth).

    - JobType validated by enum
    - Celery routing centralized in service_jobs.JOB_TYPE_TO_TASK
    """
    return service_jobs.create_and_enqueue_job(
        db,
        user_id=current_user.id,
        session_id=experiment.session_id,
        job_type=JobType.report,
        payload={
            "experiment_id": experiment.id,
            "mode": mode,
            "lang": lang,
        },
    )


def get_latest_report_for_experiment(
    db: Session,
    *,
    experiment_id: int,
) -> models.AnalysisReport | None:
    return (
        db.query(models.AnalysisReport)
        .filter(models.AnalysisReport.experiment_id == experiment_id)
        .order_by(models.AnalysisReport.created_at.desc())
        .first()
    )
