# app/api/routes_datasets.py

from uuid import UUID, uuid4

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core import storage
from app.db import models
from app.errors import AppError, SystemValidationError
from app.schemas.datasets import DatasetRead
from app.services.service_authz import require_dataset_access, require_project_access

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.post("/upload", response_model=DatasetRead, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    project_id: UUID = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Upload a CSV file and create a Dataset record.

    Flow:
    - Verify the project is accessible by the current user (authz)
    - Validate file extension (CSV only for now)
    - Parse CSV once to get shape (rows/columns)
    - Upload file to storage (S3/MinIO)
    - Persist Dataset record into DB
    """
    # 1) Authorization: project access (workspace -> project)
    _ws, _proj = require_project_access(db, project_id=project_id, current_user=current_user)

    # 2) Validate file type (simple extension check)
    filename = (file.filename or "").strip()
    if not filename.lower().endswith(".csv"):
        raise SystemValidationError(
            "Only CSV files are supported.",
            details={"filename": filename},
        )

    # 3) Read once with pandas to get shape
    try:
        # UploadFile.file is a SpooledTemporaryFile-like object
        df = pd.read_csv(file.file)
    except Exception as e:
        raise SystemValidationError(
            "Failed to parse CSV.",
            details={"filename": filename, "error": str(e)},
        )

    num_rows, num_columns = df.shape

    # 4) Reset file pointer before uploading to storage
    file.file.seek(0)

    object_key = f"datasets/{project_id}/{uuid4()}_{filename}"

    # 5) Upload to storage
    try:
        storage.upload_fileobj(file.file, object_key)
    except Exception as e:
        raise AppError(
            code="STORAGE_UPLOAD_FAILED",
            message="Failed to upload dataset to storage.",
            details={"object_key": object_key, "error": str(e)},
            http_status=500,
        )

    # 6) Persist dataset metadata to DB
    dataset = models.Dataset(
        project_id=project_id,
        session_id=None,  # Not linked to an analysis session yet
        original_filename=filename,
        s3_key=object_key,
        num_rows=int(num_rows),
        num_columns=int(num_columns),
    )

    db.add(dataset)
    db.commit()
    db.refresh(dataset)

    return dataset


@router.get("/{dataset_id}/preview")
def preview_dataset(
    dataset_id: int,
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Return the first N rows of the dataset.

    Flow:
    - Verify dataset access (workspace -> project -> dataset)
    - Download the file from storage
    - Read with pandas and return head(N) as JSON
    """
    # 1) Authorization: dataset access (workspace -> project -> [session?] -> dataset)
    _ws, _proj, _sess, dataset = require_dataset_access(db, dataset_id=dataset_id, current_user=current_user)

    # 2) Download from storage and read CSV
    try:
        buf = storage.download_fileobj(dataset.s3_key)
    except Exception as e:
        raise AppError(
            code="STORAGE_DOWNLOAD_FAILED",
            message="Failed to download dataset from storage.",
            details={"s3_key": dataset.s3_key, "error": str(e)},
            http_status=500,
        )

    try:
        df = pd.read_csv(buf)
    except Exception as e:
        raise AppError(
            code="DATASET_READ_FAILED",
            message="Failed to read dataset content.",
            details={"dataset_id": dataset_id, "s3_key": dataset.s3_key, "error": str(e)},
            http_status=500,
        )

    # 3) Convert to JSON-friendly payload
    head_df = df.head(limit)
    return {
        "columns": list(head_df.columns),
        "rows": head_df.to_dict(orient="records"),
        "total_rows": int(dataset.num_rows),
        "total_columns": int(dataset.num_columns),
    }

