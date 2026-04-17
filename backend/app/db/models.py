# app/db/models.py

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
    JSON,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base


class User(Base):
    """Application user (SaaS account)."""

    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(255), nullable=False)

    is_active = Column(Boolean, nullable=False, default=True)
    is_admin = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    workspaces = relationship("Workspace", back_populates="owner")


class Workspace(Base):
    """Tenant / organization unit. 1ユーザー=1ワークスペースでもOK。"""

    __tablename__ = "workspaces"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)

    owner_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    owner = relationship("User", back_populates="workspaces")
    projects = relationship("Project", back_populates="workspace")


class Project(Base):
    """Analysis project unit (per business problem)."""

    __tablename__ = "projects"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id"),
        nullable=False,
        index=True,
    )
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    workspace = relationship("Workspace", back_populates="projects")
    sessions = relationship("AnalysisSession", back_populates="project")


class AnalysisSession(Base):
    """One analysis run (EDA → preprocessing → features → modeling)."""

    __tablename__ = "analysis_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)

    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id"),
        nullable=False,
        index=True,
    )

    name = Column(String(255), nullable=False)
    status = Column(String(32), nullable=False, default="created")

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    project = relationship("Project", back_populates="sessions")
    datasets = relationship("Dataset", back_populates="session")
    processed_datasets = relationship("ProcessedDataset", back_populates="session")


class Dataset(Base):
    """Original uploaded dataset (CSV/Parquet/Excel)."""

    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True, autoincrement=True)

    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id"),
        nullable=False,
        index=True,
    )

    # 最初に紐づけたセッション（後から他セッションで再利用もあり）
    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=True,
        index=True,
    )

    # アップロード時の元ファイル名 (例: "sales_2024.csv")
    original_filename = Column(String(255), nullable=False)

    # MinIO / S3 上のキー (例: "datasets/<project_id>/<uuid>_sales_2024.csv")
    s3_key = Column(Text, nullable=False)

    # 行数・列数（アップロード時に pandas で計算）
    num_rows = Column(Integer, nullable=False)
    num_columns = Column(Integer, nullable=False)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    session = relationship("AnalysisSession", back_populates="datasets")


class ProcessedDataset(Base):
    """Cleaned/features dataset derived from a base Dataset."""

    __tablename__ = "processed_datasets"

    id = Column(Integer, primary_key=True, autoincrement=True)

    base_dataset_id = Column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False,
        index=True,
    )

    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=False,
        index=True,
    )

    type = Column(String(32), nullable=False)  # "cleaned" / "features" など
    path = Column(Text, nullable=False)        # S3/MinIO path
    description = Column(Text, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    metadata_json = Column(JSONB, nullable=True)
    updated_at = Column(DateTime, nullable=True)

    session = relationship("AnalysisSession", back_populates="processed_datasets")
    

class PreprocessPlan(Base):
    """Plan for handling missing values and basic preprocessing."""

    __tablename__ = "preprocess_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)

    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=False,
        index=True,
    )

    dataset_id = Column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False,
        index=True,
    )

    # どのユーザーが作ったプランかを残しておく
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    name = Column(String(255), nullable=False)         # e.g. "Auto preprocess v1"
    description = Column(Text, nullable=True)

    # 実際のプラン JSON（後でLLMに差し替え可能な形にする）
    plan_json = Column(JSONB, nullable=False)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # Phase1 追加（状態管理・LLM連携）
    status = Column(String(32), nullable=False, default="draft")
    source = Column(String(32), nullable=False, default="rule_based")

    llm_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_runs.id"),
        nullable=True,
    )

    input_hash = Column(String(64), nullable=True)
    updated_at = Column(DateTime, nullable=True)

    # relationships (必要なら)
    session = relationship("AnalysisSession")
    dataset = relationship("Dataset")
    creator = relationship("User")
    

class Job(Base):
    """非同期ジョブ（EDA / 前処理 / 特徴量 / 実験 / レポートなど）"""

    __tablename__ = "jobs"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=True,
        index=True,
    )

    job_type = Column(String(32), nullable=False)  # "ping" / "eda" / "preprocess" など
    status = Column(String(32), nullable=False, default="queued")  # queued / running / completed / failed

    payload_json = Column(JSON, nullable=True)  # 入力パラメータ
    result_json = Column(JSON, nullable=True)   # 結果サマリ or エラー情報

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


class EdaResult(Base):
    """EDA の結果を保持するテーブル"""

    __tablename__ = "eda_results"

    id = Column(Integer, primary_key=True, index=True)

    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=True,
        index=True,
    )

    dataset_id = Column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False,
        index=True,
    )

    # 列ごとの型・欠損などの概要
    summary_json = Column(JSON, nullable=False)

    # 数値の describe や相関など詳細
    stats_json = Column(JSON, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # LLM / 再現性 / キャッシュ用（Phase1 追加）
    context_json = Column(JSONB, nullable=True)
    input_hash = Column(String(64), nullable=True)
    computed_at = Column(DateTime, nullable=True)


class FeaturePlan(Base):
    __tablename__ = "feature_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)

    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=False,
        index=True,
    )

    # Usually this points to a "cleaned" ProcessedDataset
    processed_dataset_id = Column(
        Integer,
        ForeignKey("processed_datasets.id"),
        nullable=False,
        index=True,
    )

    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    # JSONB: list of FeatureSpec
    plan_json = Column(JSONB, nullable=False)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # Phase1 追加（状態管理・LLM連携）
    status = Column(String(32), nullable=False, default="draft")
    source = Column(String(32), nullable=False, default="rule_based")

    llm_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_runs.id"),
        nullable=True,
    )

    input_hash = Column(String(64), nullable=True)
    updated_at = Column(DateTime, nullable=True)

    # relationships (optional, butあると便利)
    session = relationship("AnalysisSession")
    processed_dataset = relationship("ProcessedDataset")
    creator = relationship("User")
    

# phase7

class Experiment(Base):
    __tablename__ = "experiments"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # この実験が属するセッション
    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=False,
        index=True,
    )

    # 特徴量付きデータ（ProcessedDataset.type == "features" を想定）
    processed_dataset_id = Column(
        Integer,
        ForeignKey("processed_datasets.id"),
        nullable=False,
        index=True,
    )

    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    # ターゲット列名
    target_column = Column(String(255), nullable=False)

    # "regression" / "classification" など
    task_type = Column(String(32), nullable=False)

    # 実験全体の状態: created / running / completed / failed
    status = Column(String(32), nullable=False, default="created")

    # 実験設定（モデルリスト・メトリクス・test_size など）を JSON で保存
    config_json = Column(JSONB, nullable=False)


    # Phase1 追加（LLM連携・再現性）
    source = Column(String(32), nullable=False, default="manual")

    llm_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_runs.id"),
        nullable=True,
    )

    input_hash = Column(String(64), nullable=True)
    approved_at = Column(DateTime, nullable=True)


    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    session = relationship("AnalysisSession", backref="experiments")
    processed_dataset = relationship("ProcessedDataset", backref="experiments")
    created_by_user = relationship("User", backref="experiments")


class ModelRun(Base):
    __tablename__ = "model_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)

    experiment_id = Column(
        Integer,
        ForeignKey("experiments.id"),
        nullable=False,
        index=True,
    )

    # 例: "linear_regression", "random_forest_classifier" など
    model_name = Column(String(255), nullable=False)

    # completed / failed など
    status = Column(String(32), nullable=False, default="completed")

    # 使用したハイパーパラメータ
    params_json = Column(JSONB, nullable=True)

    # スコア (accuracy, r2, mae など) をまとめて保存
    metrics_json = Column(JSONB, nullable=True)

    # 今回は単一 train/valid のみなので fold_index はオプション
    fold_index = Column(Integer, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    experiment = relationship("Experiment", backref="model_runs")


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)

    experiment_id = Column(
        Integer,
        ForeignKey("experiments.id"),
        nullable=False,
        index=True,
    )

    # レポートモード: "short" / "detailed" など
    mode = Column(String(32), nullable=False, default="short")

    # 言語: "ja" / "en"
    lang = Column(String(8), nullable=False, default="ja")

    # タイトル・サマリ
    title = Column(String(255), nullable=False)
    summary = Column(Text, nullable=True)

    # セクションや詳細なアウトラインを JSON で保存
    content_json = Column(JSONB, nullable=False)


    # Phase1 追加（LLM出力レポート strict JSON）
    report_json = Column(JSONB, nullable=True)

    # Phase1 追加（状態管理・生成元）
    status = Column(String(32), nullable=False, default="draft")
    source = Column(String(32), nullable=False, default="rule_based")

    # Phase1 追加（LLM実行の追跡）
    llm_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_runs.id"),
        nullable=True,
    )

    # Phase1 追加（キャッシュ・再現性）
    input_hash = Column(String(64), nullable=True)
    updated_at = Column(DateTime, nullable=True)


    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    experiment = relationship("Experiment", backref="analysis_reports")
    created_by_user = relationship("User", backref="analysis_reports")


###LLM実装ー追加コードー###
# --- Phase1: LLM tracking tables ---

class LLMRun(Base):
    """One execution of an LLM (prompt + input + output)."""

    __tablename__ = "llm_runs"

    # NOTE:
    # - UUID is generated by DB (gen_random_uuid()) to keep inserts consistent from any entrypoint.
    # - Ensure pgcrypto extension is enabled in Alembic migration.
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))

    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id"),
        nullable=False,
        index=True,
    )

    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id"),
        nullable=True,
        index=True,
    )

    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=True,
        index=True,
    )

    # problem / preprocess / feature / experiment / report
    run_type = Column(String(32), nullable=False)

    model_name = Column(String(128), nullable=False)
    prompt_version = Column(String(64), nullable=False)

    # Cache key for reproducibility
    input_hash = Column(String(64), nullable=False, index=True)

    input_json = Column(JSONB, nullable=False)
    output_json = Column(JSONB, nullable=True)

    # Validation result of LLM output JSON
    validation_status = Column(String(16), nullable=False, default="ok")
    validation_errors = Column(JSONB, nullable=True)

    tokens_in = Column(Integer, nullable=True)
    tokens_out = Column(Integer, nullable=True)
    cost_usd = Column(String(32), nullable=True)
    latency_ms = Column(Integer, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ProblemDefinition(Base):
    """Structured problem definition for an analysis session."""

    __tablename__ = "problem_definitions"

    id = Column(Integer, primary_key=True, autoincrement=True)

    session_id = Column(
        Integer,
        ForeignKey("analysis_sessions.id"),
        nullable=False,
        index=True,
    )

    dataset_id = Column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False,
        index=True,
    )

    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    # draft / approved / applied ... (you can extend later)
    status = Column(String(32), nullable=False, default="draft")

    # Human text + optional structured JSON
    problem_text = Column(Text, nullable=False)
    problem_json = Column(JSONB, nullable=True)

    llm_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_runs.id"),
        nullable=True,
        index=True,
    )

    input_hash = Column(String(64), nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


class ResultContext(Base):
    """Compressed context for LLM-based reporting."""

    __tablename__ = "result_contexts"

    id = Column(Integer, primary_key=True, autoincrement=True)

    experiment_id = Column(
        Integer,
        ForeignKey("experiments.id"),
        nullable=False,
        index=True,
    )

    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    # Strict JSON for downstream prompts / report generation
    context_json = Column(JSONB, nullable=False)

    input_hash = Column(String(64), nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
