# app/schemas/common_enums.py
from enum import Enum


class JobStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"


class ProblemStatus(str, Enum):
    draft = "draft"
    approved = "approved"
    archived = "archived"


class PlanStatus(str, Enum):
    draft = "draft"
    approved = "approved"
    applied = "applied"


class ExperimentStatus(str, Enum):
    created = "created"
    running = "running"
    completed = "completed"
    failed = "failed"


class ReportStatus(str, Enum):
    draft = "draft"
    completed = "completed"
    failed = "failed"


class SourceType(str, Enum):
    rule_based = "rule_based"
    llm = "llm"
    manual = "manual"


class LLMRunType(str, Enum):
    problem = "problem"
    preprocess_plan = "preprocess_plan"
    feature_plan = "feature_plan"
    experiment_config = "experiment_config"
    report = "report"

class JobType(str, Enum):
    eda = "eda"
    preprocess = "preprocess"
    features = "features"
    experiment = "experiment"
    report = "report"
    ping = "ping"
