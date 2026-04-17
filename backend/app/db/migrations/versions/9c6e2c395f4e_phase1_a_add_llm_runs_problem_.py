"""phase1 A add llm_runs problem_definitions result_contexts

Revision ID: 9c6e2c395f4e
Revises: f22296c0ab3b
Create Date: 2026-01-03 04:37:44.583923

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '9c6e2c395f4e'
down_revision: Union[str, Sequence[str], None] = 'f22296c0ab3b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # UUID を DB 側で生成するため
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")

    # 1) llm_runs
    op.create_table(
        "llm_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("analysis_sessions.id"), nullable=True),

        sa.Column("run_type", sa.String(length=32), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),

        sa.Column("input_hash", sa.String(length=64), nullable=False),

        sa.Column("input_json", postgresql.JSONB(), nullable=False),
        sa.Column("output_json", postgresql.JSONB(), nullable=True),

        sa.Column("validation_status", sa.String(length=16), nullable=False, server_default=sa.text("'ok'")),
        sa.Column("validation_errors", postgresql.JSONB(), nullable=True),

        sa.Column("tokens_in", sa.Integer(), nullable=True),
        sa.Column("tokens_out", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.String(length=32), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),

        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )

    # indexes (models.py の index=True に合わせる)
    op.create_index("ix_llm_runs_workspace_id", "llm_runs", ["workspace_id"])
    op.create_index("ix_llm_runs_project_id", "llm_runs", ["project_id"])
    op.create_index("ix_llm_runs_session_id", "llm_runs", ["session_id"])
    op.create_index("ix_llm_runs_input_hash", "llm_runs", ["input_hash"])

    # 2) problem_definitions
    op.create_table(
        "problem_definitions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),

        sa.Column("session_id", sa.Integer(), sa.ForeignKey("analysis_sessions.id"), nullable=False),
        sa.Column("dataset_id", sa.Integer(), sa.ForeignKey("datasets.id"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),

        sa.Column("status", sa.String(length=32), nullable=False, server_default=sa.text("'draft'")),

        sa.Column("problem_text", sa.Text(), nullable=False),
        sa.Column("problem_json", postgresql.JSONB(), nullable=True),

        sa.Column("llm_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("llm_runs.id"), nullable=True),
        sa.Column("input_hash", sa.String(length=64), nullable=True),

        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )

    op.create_index("ix_problem_definitions_session_id", "problem_definitions", ["session_id"])
    op.create_index("ix_problem_definitions_dataset_id", "problem_definitions", ["dataset_id"])
    op.create_index("ix_problem_definitions_created_by", "problem_definitions", ["created_by"])
    op.create_index("ix_problem_definitions_llm_run_id", "problem_definitions", ["llm_run_id"])

    # 3) result_contexts
    op.create_table(
        "result_contexts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),

        sa.Column("experiment_id", sa.Integer(), sa.ForeignKey("experiments.id"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),

        sa.Column("context_json", postgresql.JSONB(), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=True),

        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )

    op.create_index("ix_result_contexts_experiment_id", "result_contexts", ["experiment_id"])
    op.create_index("ix_result_contexts_created_by", "result_contexts", ["created_by"])


def downgrade() -> None:
    op.drop_index("ix_result_contexts_created_by", table_name="result_contexts")
    op.drop_index("ix_result_contexts_experiment_id", table_name="result_contexts")
    op.drop_table("result_contexts")

    op.drop_index("ix_problem_definitions_llm_run_id", table_name="problem_definitions")
    op.drop_index("ix_problem_definitions_created_by", table_name="problem_definitions")
    op.drop_index("ix_problem_definitions_dataset_id", table_name="problem_definitions")
    op.drop_index("ix_problem_definitions_session_id", table_name="problem_definitions")
    op.drop_table("problem_definitions")

    op.drop_index("ix_llm_runs_input_hash", table_name="llm_runs")
    op.drop_index("ix_llm_runs_session_id", table_name="llm_runs")
    op.drop_index("ix_llm_runs_project_id", table_name="llm_runs")
    op.drop_index("ix_llm_runs_workspace_id", table_name="llm_runs")
    op.drop_table("llm_runs")
