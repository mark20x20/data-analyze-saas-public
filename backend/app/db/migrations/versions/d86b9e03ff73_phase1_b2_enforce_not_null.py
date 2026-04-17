"""phase1_b2_enforce_not_null

Revision ID: d86b9e03ff73
Revises: 654d0536eb99
Create Date: 2026-01-14 14:25:08.095604

Purpose:
- Enforce NOT NULL constraints after Phase1-C backfill.
- Keep the enforcement minimal (necessary & sufficient) to avoid future migration failures.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "d86b9e03ff73"
down_revision: Union[str, Sequence[str], None] = "654d0536eb99"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Enforce NOT NULL constraints (B2)."""
    # preprocess_plans
    op.alter_column(
        "preprocess_plans",
        "status",
        existing_type=sa.String(length=32),
        nullable=False,
    )
    op.alter_column(
        "preprocess_plans",
        "source",
        existing_type=sa.String(length=32),
        nullable=False,
    )

    # feature_plans
    op.alter_column(
        "feature_plans",
        "status",
        existing_type=sa.String(length=32),
        nullable=False,
    )
    op.alter_column(
        "feature_plans",
        "source",
        existing_type=sa.String(length=32),
        nullable=False,
    )

    # analysis_reports
    op.alter_column(
        "analysis_reports",
        "status",
        existing_type=sa.String(length=32),
        nullable=False,
    )
    op.alter_column(
        "analysis_reports",
        "source",
        existing_type=sa.String(length=32),
        nullable=False,
    )

    # experiments
    op.alter_column(
        "experiments",
        "source",
        existing_type=sa.String(length=32),
        nullable=False,
    )


def downgrade() -> None:
    """Relax NOT NULL constraints (reverse of B2)."""
    # experiments
    op.alter_column(
        "experiments",
        "source",
        existing_type=sa.String(length=32),
        nullable=True,
    )

    # analysis_reports
    op.alter_column(
        "analysis_reports",
        "source",
        existing_type=sa.String(length=32),
        nullable=True,
    )
    op.alter_column(
        "analysis_reports",
        "status",
        existing_type=sa.String(length=32),
        nullable=True,
    )

    # feature_plans
    op.alter_column(
        "feature_plans",
        "source",
        existing_type=sa.String(length=32),
        nullable=True,
    )
    op.alter_column(
        "feature_plans",
        "status",
        existing_type=sa.String(length=32),
        nullable=True,
    )

    # preprocess_plans
    op.alter_column(
        "preprocess_plans",
        "source",
        existing_type=sa.String(length=32),
        nullable=True,
    )
    op.alter_column(
        "preprocess_plans",
        "status",
        existing_type=sa.String(length=32),
        nullable=True,
    )
