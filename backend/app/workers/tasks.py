# app/workers/tasks.py

from datetime import datetime

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.db import models
from app.services.service_eda import run_eda
from app.services.service_preprocess import apply_plan
from app.services import service_features  # ← 特徴量タスクを使うなら追加
from app.services import service_modeling, service_report

# ✅ Enum import (single source of truth for Job.status values)
from app.schemas.common_enums import JobStatus


@celery_app.task(name="ping")
def ping(job_id: str) -> str:
    """
    ダミータスク：
    - Job レコードを completed に更新
    - result_json に {"message": "pong"} を保存
    """
    db = SessionLocal()
    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is not None:
            job.status = JobStatus.completed.value
            job.result_json = {"message": "pong"}
            job.updated_at = datetime.utcnow()
            db.commit()
        return "pong"
    finally:
        db.close()

@celery_app.task(name="run_eda_task")
def run_eda_task(job_id: str) -> str:
    """
    EDA を実行する Celery タスク。
    - Job を running にして保存
    - dataset_id / session_id を payload から取得
    - run_eda() を実行（session_id Noneなら service_eda 側で自動作成）
    - Job.status / result_json を更新
    """
    db = SessionLocal()
    job = None

    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is None:
            return "job_not_found"

        job.status = JobStatus.running.value
        job.updated_at = datetime.utcnow()
        db.commit()

        payload = job.payload_json or {}
        dataset_id = payload.get("dataset_id")
        session_id = payload.get("session_id")  # can be None

        if dataset_id is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": "dataset_id is required"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return "invalid_payload"

        dataset = db.query(models.Dataset).filter(models.Dataset.id == dataset_id).one_or_none()
        if dataset is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": "dataset not found"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return "dataset_not_found"

        # IMPORTANT:
        # session_id is allowed to be None; service_eda.run_eda will auto-create session and return EdaResult.session_id
        eda_result = run_eda(
            db,
            dataset=dataset,
            session_id=session_id,
        )

        job.status = JobStatus.completed.value
        job.result_json = {
            "message": "eda completed",
            "eda_result_id": eda_result.id,
            "session_id": eda_result.session_id,
            "dataset_id": dataset_id,
        }
        job.updated_at = datetime.utcnow()
        db.commit()
        return "ok"

    except Exception as e:
        # IMPORTANT: rollback before writing job failure, otherwise PendingRollbackError happens
        try:
            db.rollback()
        except Exception:
            pass

        if job is not None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": str(e)}
            job.updated_at = datetime.utcnow()
            db.commit()
        raise

    finally:
        db.close()


@celery_app.task(name="run_preprocess_task")
def run_preprocess_task(job_id: str) -> str:
    """
    Celery task to apply a preprocess plan.
    """

    db = SessionLocal()
    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is None:
            return "job_not_found"

        job.status = JobStatus.running.value
        job.updated_at = datetime.utcnow()
        db.commit()

        payload = job.payload_json or {}
        plan_id = payload.get("plan_id")

        if plan_id is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": "plan_id is required"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return "invalid_payload"

        processed = apply_plan(db, plan_id=plan_id)

        job.status = JobStatus.completed.value
        job.result_json = {
            "message": "preprocess completed",
            "processed_dataset_id": processed.id,
            "path": processed.path,
        }
        job.updated_at = datetime.utcnow()
        db.commit()

        return "ok"

    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        if "job" in locals() and job is not None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": str(e)}
            job.updated_at = datetime.utcnow()
            db.commit()
        raise
    finally:
        db.close()


@celery_app.task(name="run_feature_task")
def run_feature_task(job_id: str) -> str:
    db = SessionLocal()

    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is None:
            return "job_not_found"

        job.status = JobStatus.running.value
        job.updated_at = datetime.utcnow()
        db.commit()

        payload = job.payload_json or {}
        plan_id = payload.get("plan_id")
        if plan_id is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": "plan_id is required"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return "invalid_payload"

        processed = service_features.apply_feature_plan(db, plan_id=plan_id)

        job.status = JobStatus.completed.value
        job.result_json = {
            "message": "feature generation completed",
            "processed_dataset_id": processed.id,
            "path": processed.path,
        }
        job.updated_at = datetime.utcnow()
        db.commit()

        return "ok"

    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        if "job" in locals() and job is not None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": str(e)}
            job.updated_at = datetime.utcnow()
            db.commit()
        raise
    finally:
        db.close()


@celery_app.task(name="run_experiment_task")
def run_experiment_task(job_id: str) -> None:
    """
    Experiment を実行する Celery タスク。
    Job.payload_json から experiment_id を取得して実行する。
    """
    db = SessionLocal()
    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is None:
            return

        payload = job.payload_json or {}
        experiment_id = payload.get("experiment_id")
        if experiment_id is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": "experiment_id missing in payload"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return

        experiment = (
            db.query(models.Experiment)
            .filter(models.Experiment.id == experiment_id)
            .one_or_none()
        )
        if experiment is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": f"Experiment {experiment_id} not found"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return

        job.status = JobStatus.running.value
        job.updated_at = datetime.utcnow()
        db.commit()

        # 実験実行
        service_modeling.run_experiment(db, experiment=experiment)

        job.status = JobStatus.completed.value
        job.updated_at = datetime.utcnow()
        job.result_json = {"message": "experiment completed", "experiment_id": experiment_id}
        db.commit()
    except Exception as exc:  # noqa: BLE001
        try:
            db.rollback()
        except Exception:
            pass
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is not None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": str(exc)}
            job.updated_at = datetime.utcnow()
            db.commit()
    finally:
        db.close()


@celery_app.task(name="run_report_task")
def run_report_task(job_id: str) -> None:
    """
    レポート生成を行う Celery タスク。
    Job.payload_json から experiment_id / mode / lang を取得する。
    """
    db = SessionLocal()
    try:
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is None:
            return

        payload = job.payload_json or {}
        experiment_id = payload.get("experiment_id")
        mode = payload.get("mode", "short")
        lang = payload.get("lang", "ja")

        if experiment_id is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": "experiment_id missing in payload"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return

        experiment = (
            db.query(models.Experiment)
            .filter(models.Experiment.id == experiment_id)
            .one_or_none()
        )
        if experiment is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": f"Experiment {experiment_id} not found"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return

        user = (
            db.query(models.User)
            .filter(models.User.id == job.user_id)
            .one_or_none()
        )
        if user is None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": "User not found for job"}
            job.updated_at = datetime.utcnow()
            db.commit()
            return

        job.status = JobStatus.running.value
        job.updated_at = datetime.utcnow()
        db.commit()

        report = service_report.generate_analysis_report(
            db,
            experiment=experiment,
            mode=mode,
            lang=lang,
            current_user=user,
        )

        job.status = JobStatus.completed.value
        job.updated_at = datetime.utcnow()
        job.result_json = {
            "message": "report generated",
            "experiment_id": experiment_id,
            "report_id": report.id,
        }
        db.commit()
    except Exception as exc:  # noqa: BLE001
        try:
            db.rollback()
        except Exception:
            pass
        job = db.query(models.Job).filter(models.Job.id == job_id).one_or_none()
        if job is not None:
            job.status = JobStatus.failed.value
            job.result_json = {"error": str(exc)}
            job.updated_at = datetime.utcnow()
            db.commit()
    finally:
        db.close()
