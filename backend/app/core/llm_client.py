# app/core/llm_client.py
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Optional, Type, Union

import openai
from openai import OpenAI
from pydantic import BaseModel

from app.core.config import settings
from app.core.constants import LLM_PRICE_PER_1M
from app.errors import LLMUpstreamError

_openai_client: OpenAI | None = None


def _get_openai_client() -> OpenAI:
    """
    Lazily initialize OpenAI client.

    IMPORTANT:
    - We read OPENAI_API_KEY from app.core.config.settings
      so .env loading is centralized in Settings.
    """
    global _openai_client

    api_key = getattr(settings, "OPENAI_API_KEY", None)
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Put it in backend/.env (OPENAI_API_KEY=...) "
            "or export it as an environment variable."
        )

    if _openai_client is None:
        _openai_client = OpenAI(api_key=api_key)

    return _openai_client


def canonicalize_json(obj: Any) -> str:
    """
    Canonicalize JSON for hashing and stable prompts.
    - sort_keys=True for deterministic order
    - separators without spaces to stabilize output
    - ensure_ascii=False so Japanese stays readable
    """
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _normalize_run_type(run_type: Union[str, Any]) -> str:
    """
    Accept either:
    - str (e.g., "problem")
    - Enum-like (has .value)
    and normalize to the DB-storable string.
    """
    if hasattr(run_type, "value"):
        return str(run_type.value)
    return str(run_type)


def make_input_hash(
    *,
    run_type: Union[str, Any],
    input_json: dict[str, Any],
    prompt_version: str,
    model_name: str,
) -> str:
    """
    Deterministic SHA256 hash used for cache key in Phase2-3.

    IMPORTANT:
      The hash must change if any of the following change:
        - run_type
        - model_name
        - prompt_version
        - input_json (content)
    """
    rt = _normalize_run_type(run_type)

    payload = {
        "run_type": rt,
        "model_name": model_name,
        "prompt_version": prompt_version,
        "input_json": input_json,
    }
    s = canonicalize_json(payload)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _calculate_cost_usd(
    *,
    model_name: str,
    tokens_in: Optional[int],
    tokens_out: Optional[int],
) -> Optional[float]:
    """
    Return estimated cost in USD for a single API call.
    Returns None if the model is not in LLM_PRICE_PER_1M or either token
    count is missing — callers treat None as "unknown, skip".
    """
    pricing = LLM_PRICE_PER_1M.get(model_name)
    if pricing is None or tokens_in is None or tokens_out is None:
        return None
    return (tokens_in * pricing["input"] + tokens_out * pricing["output"]) / 1_000_000


def _call_llm_provider(
    *,
    model_name: str,
    messages: list[dict[str, str]],
) -> tuple[str, dict[str, Any]]:
    """
    OpenAI Chat Completions API implementation (SDK v2 compatible).

    Returns:
      raw_text (JSON string)
      usage dict
    """
    if len(messages) < 2:
        raise ValueError("messages must contain at least system + user")

    client = _get_openai_client()

    t0 = time.time()
    try:
        resp = client.chat.completions.create(
            model=model_name,
            messages=messages,
            temperature=0.0,  # JSON安定性のため
        )
    except openai.APIError as exc:
        details: dict[str, Any] = {
            "provider": "openai",
            "original_error_type": type(exc).__name__,
            "model_name": model_name,
        }
        if hasattr(exc, "response") and exc.response is not None:
            details["status_code"] = exc.response.status_code
        raise LLMUpstreamError(str(exc), details=details) from exc
    latency_ms = int((time.time() - t0) * 1000)

    choice = resp.choices[0]
    output_text = choice.message.content
    if not output_text:
        raise RuntimeError("OpenAI response has empty content")

    tokens_in = getattr(resp.usage, "prompt_tokens", None)
    tokens_out = getattr(resp.usage, "completion_tokens", None)
    usage = {
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": _calculate_cost_usd(
            model_name=model_name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        ),
        "latency_ms": latency_ms,
        "model_name": model_name,
    }

    return output_text, usage



def run_llm(
    *,
    run_type: Union[str, Any],
    input_json: dict[str, Any],
    schema: Optional[Type[BaseModel]] = None,
    prompt_version: str = "v1",
    model_name: Optional[str] = None,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """
    Phase2-1 / Phase2-2: Normalized LLM runner (single entry point).
    - Always returns JSON dict (parsed)
    - If schema is provided: validates strictly (extra=forbid)
    - On validation error: retry once with error feedback to the model

    Returns:
      output_json: dict
      usage: dict
      input_hash: str
    """
    # ---------- normalize inputs ----------
    rt = _normalize_run_type(run_type)
    model = model_name or getattr(settings, "OPENAI_MODEL_DEFAULT", "gpt-4.1-mini")

    input_hash = make_input_hash(
        run_type=rt,
        input_json=input_json,
        prompt_version=prompt_version,
        model_name=model,
    )

    # ---------- base safety rules ----------
    base_rules = (
        "You are a data-analysis assistant.\n"
        "Rules:\n"
        "- Output JSON only (no markdown, no prose).\n"
        "- Do not invent numeric results.\n"
        "- Do not make claims without evidence.\n"
        "- Always include: assumptions, evidence, warnings_ack.\n"
        "- warnings_ack.seen MUST be true.\n"
    )

    # ---------- system prompt ----------
    if schema is not None:
        json_schema = schema.model_json_schema()
        allowed_keys = list(schema.model_fields.keys())

        system_prompt = (
            base_rules
            + "\nSTRICT OUTPUT CONTRACT:\n"
            + "- Return a single JSON object that conforms EXACTLY to the JSON_SCHEMA.\n"
            + "- Do NOT add any keys that are not defined.\n"
            + "- Do NOT omit required keys.\n"
            + "- For Literal/Enum fields, you MUST use one of the allowed literal strings exactly.\n"
            + "- Do NOT use class names like 'LogisticRegression'. Use the exact literal values defined in the schema.\n"
            + f"- Allowed top-level keys are exactly: {allowed_keys}\n"
            + "\nJSON_SCHEMA:\n"
            + canonicalize_json(json_schema)
        )

        user_payload = {
            "run_type": rt,
            "prompt_version": prompt_version,
            "instruction": (
                "Return ONLY a JSON object that matches the schema exactly. "
                "No explanations, no markdown, no extra text."
            ),
            "input": input_json,
        }
    else:
        system_prompt = (
            base_rules
            + "\nMINIMUM OUTPUT FORMAT:\n"
            + '{ "assumptions": [...], '
              '"evidence": [{"ref": "...", "note": "..."}], '
              '"warnings_ack": {"seen": true, "items": [...] } }\n'
        )
        user_payload = {
            "run_type": rt,
            "prompt_version": prompt_version,
            "instruction": "Return ONLY a single JSON object. No extra text.",
            "input": input_json,
        }

    # ---------- helper: call -> parse ----------
    def _call_and_parse(messages: list[dict[str, str]]) -> tuple[dict[str, Any], dict[str, Any]]:
        raw_text, usage_local = _call_llm_provider(model_name=model, messages=messages)
        try:
            parsed: dict[str, Any] = json.loads(raw_text)
        except json.JSONDecodeError as e:
            raise ValueError(f"LLM returned invalid JSON. raw_text={raw_text[:300]}...") from e
        return parsed, usage_local

    # ---------- 1st attempt ----------
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": canonicalize_json(user_payload)},
    ]
    output_json, usage = _call_and_parse(messages)

    # ---------- strict validation (+ one retry on failure) ----------
    if schema is not None:
        try:
            validated = schema.model_validate(output_json)
            output_json = validated.model_dump()
        except Exception as e:
            # pydantic ValidationError, ValueError in model validators, etc.
            # Retry once with error feedback (self-repair)
            repair_payload = {
                "instruction": (
                    "Your previous JSON did not match the schema. "
                    "Fix the JSON to satisfy the schema exactly.\n"
                    "Return ONLY the corrected JSON object."
                ),
                "validation_error": str(e),
                "previous_json": output_json,
                "input": input_json,
                "run_type": rt,
                "prompt_version": prompt_version,
            }

            repair_messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": canonicalize_json(user_payload)},
                {"role": "assistant", "content": canonicalize_json(output_json)},
                {"role": "user", "content": canonicalize_json(repair_payload)},
            ]

            output_json2, usage2 = _call_and_parse(repair_messages)

            # merge usage (best effort) — sum both call costs into cost_usd
            cost1 = usage.get("cost_usd")
            cost2 = usage2.get("cost_usd")
            if cost1 is not None or cost2 is not None:
                total_cost: Optional[float] = (cost1 or 0.0) + (cost2 or 0.0)
            else:
                total_cost = None
            usage = {
                **usage,
                "cost_usd": total_cost,
                "retry": True,
                "retry_tokens_in": usage2.get("tokens_in"),
                "retry_tokens_out": usage2.get("tokens_out"),
                "retry_latency_ms": usage2.get("latency_ms"),
            }

            validated2 = schema.model_validate(output_json2)
            output_json = validated2.model_dump()

    return output_json, usage, input_hash
