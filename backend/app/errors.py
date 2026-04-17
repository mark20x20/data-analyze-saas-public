# app/errors.py
from typing import Any, Dict, Optional


class AppError(Exception):
    """
    Base application error.
    All custom errors MUST inherit from this class.
    """

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: Optional[Dict[str, Any]] = None,
        http_status: Optional[int] = None,
    ):
        self.code = code                    # machine-readable error code
        self.message = message              # human-readable message
        self.details = details or {}        # structured details for debug/UI
        self.http_status = http_status      # optional HTTP status override
        super().__init__(message)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


# =========================
# Auth / Permission Errors
# =========================

class AuthzError(AppError):
    """Permission / ownership violation"""

    def __init__(
        self,
        message: str = "Permission denied",
        *,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            code="AUTHZ_DENIED",
            message=message,
            details=details,
            http_status=403,
        )


class NotFoundError(AppError):
    """Requested resource not found"""

    def __init__(
        self,
        message: str = "Resource not found",
        *,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            code="NOT_FOUND",
            message=message,
            details=details,
            http_status=404,
        )


# =========================
# Validation Errors
# =========================

class SystemValidationError(AppError):
    """
    Validation error caused by system rules
    (e.g. invalid column, forbidden operation, missing dependency)
    """

    def __init__(
        self,
        message: str = "Invalid request",
        *,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            code="SYSTEM_VALIDATION_ERROR",
            message=message,
            details=details,
            http_status=422,
        )


class LLMValidationError(AppError):
    """
    LLM output schema validation failed.
    IMPORTANT: This error MUST be saved to llm_runs with validation_status='invalid'
    """

    def __init__(
        self,
        message: str = "LLM output validation failed",
        *,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            code="LLM_SCHEMA_INVALID",
            message=message,
            details=details,
            http_status=422,
        )


# =========================
# LLM / External Errors
# =========================

class LLMUpstreamError(AppError):
    """
    Error caused by LLM provider (timeout, rate limit, 5xx, etc.)
    """

    def __init__(
        self,
        message: str = "LLM provider error",
        *,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            code="LLM_UPSTREAM_ERROR",
            message=message,
            details=details,
            http_status=502,
        )


# =========================
# Usage / Quota Errors
# =========================

class UsageLimitError(AppError):
    """
    Workspace has reached its LLM run limit.
    Raised before calling run_llm() to prevent runaway usage.
    """

    def __init__(
        self,
        message: str = "LLM usage limit reached",
        *,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            code="USAGE_LIMIT_EXCEEDED",
            message=message,
            details=details,
            http_status=429,
        )


# =========================
# Job / Worker Errors
# =========================

class JobExecutionError(AppError):
    """
    Error during background job execution.
    Used mainly inside Celery tasks.
    """

    def __init__(
        self,
        message: str = "Job execution failed",
        *,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            code="JOB_EXECUTION_FAILED",
            message=message,
            details=details,
            http_status=None,  # worker-side error (not HTTP)
        )
