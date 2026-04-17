from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Dict, Optional, Iterable
from uuid import UUID

import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core import storage
from app.core.constants import CONTEXT_PACK_LIMITS
from app.db import models
from app.schemas.common_enums import JobType
from app.services import service_jobs


def _load_dataset_to_dataframe(dataset: models.Dataset) -> pd.DataFrame:
    buf = storage.download_fileobj(dataset.s3_key)
    df = pd.read_csv(buf)
    return df


def _truncate_string(value: Any, max_len: int) -> str:
    s = str(value)
    if len(s) > max_len:
        return s[:max_len] + "..."
    return s


_EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
_PHONE_RE = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")

_PII_COLNAME_HINTS = (
    "email", "e-mail", "mail",
    "phone", "tel", "mobile", "contact",
    "name", "fullname", "full_name",
    "address", "postcode", "zip",
)


def detect_pii_columns(summary_json: Dict[str, Dict[str, Any]]) -> list[str]:
    pii_cols: list[str] = []
    for col, info in (summary_json or {}).items():
        col_lower = col.lower()
        if any(h in col_lower for h in _PII_COLNAME_HINTS):
            pii_cols.append(col)
            continue

        examples = info.get("examples") or []
        for x in examples:
            if x is None:
                continue
            s = str(x)
            if _EMAIL_RE.search(s) or _PHONE_RE.search(s):
                pii_cols.append(col)
                break

    return sorted(set(pii_cols))


def mask_samples(
    samples: list[dict[str, Any]],
    pii_columns: Iterable[str],
    *,
    mask_token: str = "***",
) -> list[dict[str, Any]]:
    pii_set = set(pii_columns or [])
    out: list[dict[str, Any]] = []
    for row in samples:
        new_row: dict[str, Any] = dict(row)
        for c in pii_set:
            if c in new_row and new_row[c] is not None:
                new_row[c] = mask_token
        out.append(new_row)
    return out


def _apply_limits_to_eda_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    limits = CONTEXT_PACK_LIMITS

    # Truncate columns list first — this becomes the single source of truth
    # for which columns are allowed in all other context_json sub-structures.
    cols = payload.get("columns") or []
    payload["columns"] = cols[: limits["columns"]]
    allowed_cols = {entry["name"] for entry in payload["columns"] if isinstance(entry, dict)}

    # Filter summary and stats to the same column universe as columns.
    summary = payload.get("summary") or {}
    payload["summary"] = {k: v for k, v in summary.items() if k in allowed_cols}

    stats = payload.get("stats") or {}
    payload["stats"] = {k: v for k, v in stats.items() if k in allowed_cols}

    # Trim sample rows: cap row count, drop non-allowed column keys, truncate strings.
    max_sample_rows = limits["samples"]
    max_str_len = limits["string_max_len"]
    samples = payload.get("samples") or []
    trimmed_samples = []
    for row in samples[:max_sample_rows]:
        new_row = {}
        for k, v in (row or {}).items():
            if k not in allowed_cols:
                continue
            new_row[k] = None if v is None else _truncate_string(v, max_str_len)
        trimmed_samples.append(new_row)
    payload["samples"] = trimmed_samples

    warnings = payload.get("warnings") or []
    payload["warnings"] = warnings[: limits["max_warnings"]]

    return payload


def apply_limits(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _apply_limits_to_eda_payload(payload)


def _ensure_session_for_dataset(
    db: Session,
    *,
    dataset: models.Dataset,
    session_id: Optional[int],
) -> int:

    if session_id is not None:
        s = (
            db.query(models.AnalysisSession)
            .filter(models.AnalysisSession.id == session_id)
            .one_or_none()
        )
        if s is None:
            raise ValueError("AnalysisSession not found.")
        if s.project_id != dataset.project_id:
            raise ValueError("AnalysisSession.project_id does not match Dataset.project_id.")
        return s.id

    if dataset.session_id is not None:
        return dataset.session_id

    existing_count = (
        db.query(func.count(models.AnalysisSession.id))
        .filter(models.AnalysisSession.project_id == dataset.project_id)
        .scalar()
        or 0
    )
    auto_name = f"Session {existing_count + 1}"

    now = datetime.utcnow()

    s = models.AnalysisSession(
        project_id=dataset.project_id,
        name=auto_name,
        status="created",
        created_at=now,
        updated_at=now,
    )
    db.add(s)
    db.flush()

    dataset.session_id = s.id
    dataset.updated_at = now
    db.add(dataset)

    db.commit()
    db.refresh(s)
    return s.id


def run_eda(
    db: Session,
    *,
    dataset: models.Dataset,
    session_id: Optional[int],
) -> models.EdaResult:

    if dataset is None:
        raise ValueError("Dataset is required.")

    sid = _ensure_session_for_dataset(db, dataset=dataset, session_id=session_id)

    df = _load_dataset_to_dataframe(dataset)

    summary_json: Dict[str, Any] = {}
    stats_json: Dict[str, Any] = {}

    for col in df.columns:
        series = df[col]
        summary_json[col] = {
            "dtype": str(series.dtype),
            "n_missing": int(series.isna().sum()),
            "n_unique": int(series.nunique(dropna=True)),
            "examples": [x for x in series.dropna().head(3).tolist()],
        }

    numeric_cols = df.select_dtypes(include=["number"]).columns.tolist()
    for col in numeric_cols:
        s = df[col]
        stats_json[col] = {
            "mean": None if s.dropna().empty else float(s.mean()),
            "std": None if s.dropna().empty else float(s.std()),
            "min": None if s.dropna().empty else float(s.min()),
            "max": None if s.dropna().empty else float(s.max()),
        }

    pii_cols = detect_pii_columns(summary_json)

    samples = df.to_dict(orient="records")
    samples = mask_samples(samples, pii_cols)

    warnings: list[str] = []
    if len(df) < 100:
        warnings.append("small_data")
    if pii_cols:
        warnings.append("pii_suspected")
    if len(df.columns) > CONTEXT_PACK_LIMITS["columns"]:
        warnings.append("columns_truncated")
    total_cells = len(df) * len(df.columns)
    if total_cells > 0:
        overall_missing_ratio = df.isna().sum().sum() / total_cells
        if overall_missing_ratio > 0.1:
            warnings.append("high_missing_rate")

    now = datetime.utcnow()

    context_json: Dict[str, Any] = {
        "dataset": {
            "dataset_id": dataset.id,
            "session_id": sid,
            "computed_at": now.isoformat(),
        },
        "columns": [{"name": c, "dtype": summary_json.get(c, {}).get("dtype")} for c in df.columns],
        "summary": summary_json,
        "stats": stats_json,
        "pii_columns": pii_cols,
        "samples": samples,
        "warnings": warnings,
    }

    context_json = apply_limits(context_json)

    eda_result = models.EdaResult(
        session_id=sid,
        dataset_id=dataset.id,
        summary_json=summary_json,
        stats_json=stats_json,
        context_json=context_json,
        created_at=now,
        computed_at=now,  # ✅ 修正ポイント（updated_at削除）
    )

    db.add(eda_result)
    db.commit()
    db.refresh(eda_result)

    return eda_result


def enqueue_eda_job(
    db: Session,
    *,
    user_id: UUID,
    session_id: Optional[int],
    dataset_id: int,
) -> models.Job:
    return service_jobs.create_and_enqueue_job(
        db,
        user_id=user_id,
        session_id=session_id,
        job_type=JobType.eda,
        payload={
            "session_id": session_id,
            "dataset_id": dataset_id,
        },
    )


def get_latest_eda_result(db: Session, *, session_id: int) -> Optional[models.EdaResult]:
    return (
        db.query(models.EdaResult)
        .filter(models.EdaResult.session_id == session_id)
        .order_by(models.EdaResult.created_at.desc())
        .first()
    )