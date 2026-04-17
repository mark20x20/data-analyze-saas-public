"""phase1_c_backfill_defaults

Revision ID: 654d0536eb99
Revises: 9bfc94224733
Create Date: 2026-01-14 14:24:15.705031

Purpose:
- Backfill NULL values for columns that will be enforced as NOT NULL in Phase1-B2.
- Safe to run even when tables are empty (no-op).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "654d0536eb99"
down_revision: Union[str, Sequence[str], None] = "9bfc94224733"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Defaults for backfill (align with your app enums/logic)
DEFAULT_PLAN_STATUS = "draft"
DEFAULT_REPORT_STATUS = "draft"
DEFAULT_SOURCE = "rule_based"


def upgrade() -> None:
    """Backfill NULL values before NOT NULL enforcement (B2)."""
    bind = op.get_bind()

    # preprocess_plans: status/source must be NOT NULL in B2
    bind.execute(
        sa.text(
            """
            UPDATE preprocess_plans
            SET status = :status
            WHERE status IS NULL
            """
        ),
        {"status": DEFAULT_PLAN_STATUS},
    )
    bind.execute(
        sa.text(
            """
            UPDATE preprocess_plans
            SET source = :source
            WHERE source IS NULL
            """
        ),
        {"source": DEFAULT_SOURCE},
    )

    # feature_plans: status/source must be NOT NULL in B2
    bind.execute(
        sa.text(
            """
            UPDATE feature_plans
            SET status = :status
            WHERE status IS NULL
            """
        ),
        {"status": DEFAULT_PLAN_STATUS},
    )
    bind.execute(
        sa.text(
            """
            UPDATE feature_plans
            SET source = :source
            WHERE source IS NULL
            """
        ),
        {"source": DEFAULT_SOURCE},
    )

    # analysis_reports: status/source must be NOT NULL in B2
    bind.execute(
        sa.text(
            """
            UPDATE analysis_reports
            SET status = :status
            WHERE status IS NULL
            """
        ),
        {"status": DEFAULT_REPORT_STATUS},
    )
    bind.execute(
        sa.text(
            """
            UPDATE analysis_reports
            SET source = :source
            WHERE source IS NULL
            """
        ),
        {"source": DEFAULT_SOURCE},
    )

    # experiments: source must be NOT NULL in B2
    bind.execute(
        sa.text(
            """
            UPDATE experiments
            SET source = :source
            WHERE source IS NULL
            """
        ),
        {"source": DEFAULT_SOURCE},
    )


def downgrade() -> None:
    """No-op downgrade.

    Reason:
    - Backfill is a data migration. Reverting data values is not required and can be unsafe.
    """
    pass
