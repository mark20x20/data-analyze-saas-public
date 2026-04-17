"""add preprocess_plans

Revision ID: da5ffcaedf7c
Revises: 0aa20d4b7a7e
Create Date: 2025-12-05 18:50:01.548269
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "da5ffcaedf7c"
down_revision: Union[str, Sequence[str], None] = "0aa20d4b7a7e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: create preprocess_plans table."""
    op.create_table(
        "preprocess_plans",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("analysis_sessions.id"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id",
            sa.Integer(),
            sa.ForeignKey("datasets.id"),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("plan_json", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    op.create_index(
        "ix_preprocess_plans_session_id",
        "preprocess_plans",
        ["session_id"],
    )
    op.create_index(
        "ix_preprocess_plans_dataset_id",
        "preprocess_plans",
        ["dataset_id"],
    )
    op.create_index(
        "ix_preprocess_plans_created_by",
        "preprocess_plans",
        ["created_by"],
    )


def downgrade() -> None:
    """Downgrade schema: drop preprocess_plans table and its indexes."""
    op.drop_index(
        "ix_preprocess_plans_created_by",
        table_name="preprocess_plans",
    )
    op.drop_index(
        "ix_preprocess_plans_dataset_id",
        table_name="preprocess_plans",
    )
    op.drop_index(
        "ix_preprocess_plans_session_id",
        table_name="preprocess_plans",
    )
    op.drop_table("preprocess_plans")
