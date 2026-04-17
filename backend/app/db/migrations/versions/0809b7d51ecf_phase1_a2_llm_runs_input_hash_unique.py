"""phase1_a2_llm_runs_input_hash_unique

Revision ID: 0809b7d51ecf
Revises: d86b9e03ff73
Create Date: 2026-01-14

Purpose:
- Make llm_runs.input_hash unique to enable reliable cache.
- Replace existing non-unique index (ix_llm_runs_input_hash) with a unique one.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0809b7d51ecf"
down_revision: Union[str, Sequence[str], None] = "d86b9e03ff73"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


INDEX_NAME = "ix_llm_runs_input_hash"
TABLE_NAME = "llm_runs"
COLUMN_NAME = "input_hash"


def upgrade() -> None:
    """Upgrade schema: enforce uniqueness on llm_runs.input_hash."""
    # 1) Drop existing non-unique index (created by earlier migrations)
    op.drop_index(INDEX_NAME, table_name=TABLE_NAME)

    # 2) Recreate as unique index (same name for simplicity)
    op.create_index(
        INDEX_NAME,
        TABLE_NAME,
        [COLUMN_NAME],
        unique=True,
    )


def downgrade() -> None:
    """Downgrade schema: revert unique index back to non-unique."""
    op.drop_index(INDEX_NAME, table_name=TABLE_NAME)
    op.create_index(
        INDEX_NAME,
        TABLE_NAME,
        [COLUMN_NAME],
        unique=False,
    )
