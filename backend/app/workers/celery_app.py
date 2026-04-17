# app/workers/celery_app.py

from celery import Celery

from app.core.config import settings

# Celery インスタンス
celery_app = Celery(
    "data_analyze_saas",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

# 基本設定（JSON 固定でOK）
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    include=["app.workers.tasks"],
)
