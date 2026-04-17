# app/core/constants.py
from __future__ import annotations

from typing import Final, TypedDict


class ContextPackLimits(TypedDict):
    columns: int
    signals: int
    categorical_top_values: int
    samples: int
    string_max_len: int
    max_warnings: int


# Context Pack limits (Phase0 fixed)
CONTEXT_PACK_LIMITS: Final[ContextPackLimits] = {
    "columns": 60,                 # max number of columns to include
    "signals": 20,                 # MI/Permutation/corr top-k
    "categorical_top_values": 10,  # top values per categorical column
    "samples": 5,                  # number of sample rows
    "string_max_len": 32,          # truncate long strings
    "max_warnings": 20,            # max warnings per EDA result
}

# LLM prompt versioning (cache invalidation key)
DEFAULT_LLM_PROMPT_VERSION: Final[str] = "v1"

# Model name can be overridden by settings; keep a safe default here
DEFAULT_LLM_MODEL: Final[str] = "gpt-4.1-mini"

# Global per-workspace LLM run limit (circuit breaker — not a billing tier).
# Prevents runaway usage before plan-tier enforcement is implemented.
# Change this value or replace with a config/DB-driven approach in a later step.
LLM_RUN_LIMIT_PER_WORKSPACE: Final[int] = 1000

# OpenAI token pricing: USD per 1 million tokens (input / output).
# Update this table when model prices change or new models are added.
# Unknown models return None from _calculate_cost_usd — no hard failure.
LLM_PRICE_PER_1M: Final[dict[str, dict[str, float]]] = {
    "gpt-4.1":           {"input": 2.00,  "output": 8.00},
    "gpt-4.1-mini":      {"input": 0.40,  "output": 1.60},
    "gpt-4o":            {"input": 2.50,  "output": 10.00},
    "gpt-4o-mini":       {"input": 0.15,  "output": 0.60},
    "gpt-4-turbo":       {"input": 10.00, "output": 30.00},
    "gpt-4-turbo-preview": {"input": 10.00, "output": 30.00},
    "gpt-4":             {"input": 30.00, "output": 60.00},
    "gpt-3.5-turbo":     {"input": 0.50,  "output": 1.50},
}
