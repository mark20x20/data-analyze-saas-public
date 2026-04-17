"""phase1 B1 extend existing tables (nullable-first)

Revision ID: 9bfc94224733
Revises: 9c6e2c395f4e
Create Date: 2026-01-03 05:30:55.199446

NOTE:
- This revision is rewritten to be "B1" style: add columns as nullable=True first.
- Backfill (Phase1-C) and NOT NULL enforcement (Phase1-B2) should be done in later revisions.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "9bfc94224733"
down_revision: Union[str, Sequence[str], None] = "9c6e2c395f4e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema (B1: nullable-first)."""
    # analysis_reports
    op.add_column(
        "analysis_reports",
        sa.Column("report_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("analysis_reports", sa.Column("status", sa.String(length=32), nullable=True))
    op.add_column("analysis_reports", sa.Column("source", sa.String(length=32), nullable=True))
    op.add_column("analysis_reports", sa.Column("llm_run_id", sa.UUID(), nullable=True))
    op.add_column("analysis_reports", sa.Column("input_hash", sa.String(length=64), nullable=True))
    op.add_column("analysis_reports", sa.Column("updated_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(None, "analysis_reports", "llm_runs", ["llm_run_id"], ["id"])

    # eda_results
    op.add_column(
        "eda_results",
        sa.Column("context_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("eda_results", sa.Column("input_hash", sa.String(length=64), nullable=True))
    op.add_column("eda_results", sa.Column("computed_at", sa.DateTime(), nullable=True))

    # experiments
    op.add_column("experiments", sa.Column("source", sa.String(length=32), nullable=True))
    op.add_column("experiments", sa.Column("llm_run_id", sa.UUID(), nullable=True))
    op.add_column("experiments", sa.Column("input_hash", sa.String(length=64), nullable=True))
    op.add_column("experiments", sa.Column("approved_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(None, "experiments", "llm_runs", ["llm_run_id"], ["id"])

    # feature_plans
    op.add_column("feature_plans", sa.Column("status", sa.String(length=32), nullable=True))
    op.add_column("feature_plans", sa.Column("source", sa.String(length=32), nullable=True))
    op.add_column("feature_plans", sa.Column("llm_run_id", sa.UUID(), nullable=True))
    op.add_column("feature_plans", sa.Column("input_hash", sa.String(length=64), nullable=True))
    op.add_column("feature_plans", sa.Column("updated_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(None, "feature_plans", "llm_runs", ["llm_run_id"], ["id"])

    # preprocess_plans
    op.add_column("preprocess_plans", sa.Column("status", sa.String(length=32), nullable=True))
    op.add_column("preprocess_plans", sa.Column("source", sa.String(length=32), nullable=True))
    op.add_column("preprocess_plans", sa.Column("llm_run_id", sa.UUID(), nullable=True))
    op.add_column("preprocess_plans", sa.Column("input_hash", sa.String(length=64), nullable=True))
    op.add_column("preprocess_plans", sa.Column("updated_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(None, "preprocess_plans", "llm_runs", ["llm_run_id"], ["id"])

    # processed_datasets
    op.add_column(
        "processed_datasets",
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("processed_datasets", sa.Column("updated_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("processed_datasets", "updated_at")
    op.drop_column("processed_datasets", "metadata_json")

    op.drop_constraint(None, "preprocess_plans", type_="foreignkey")
    op.drop_column("preprocess_plans", "updated_at")
    op.drop_column("preprocess_plans", "input_hash")
    op.drop_column("preprocess_plans", "llm_run_id")
    op.drop_column("preprocess_plans", "source")
    op.drop_column("preprocess_plans", "status")

    op.drop_constraint(None, "feature_plans", type_="foreignkey")
    op.drop_column("feature_plans", "updated_at")
    op.drop_column("feature_plans", "input_hash")
    op.drop_column("feature_plans", "llm_run_id")
    op.drop_column("feature_plans", "source")
    op.drop_column("feature_plans", "status")

    op.drop_constraint(None, "experiments", type_="foreignkey")
    op.drop_column("experiments", "approved_at")
    op.drop_column("experiments", "input_hash")
    op.drop_column("experiments", "llm_run_id")
    op.drop_column("experiments", "source")

    op.drop_column("eda_results", "computed_at")
    op.drop_column("eda_results", "input_hash")
    op.drop_column("eda_results", "context_json")

    op.drop_constraint(None, "analysis_reports", type_="foreignkey")
    op.drop_column("analysis_reports", "updated_at")
    op.drop_column("analysis_reports", "input_hash")
    op.drop_column("analysis_reports", "llm_run_id")
    op.drop_column("analysis_reports", "source")
    op.drop_column("analysis_reports", "status")
    op.drop_column("analysis_reports", "report_json")
