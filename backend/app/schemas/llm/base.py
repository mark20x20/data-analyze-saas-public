# app/schemas/llm/base.py

from __future__ import annotations

from typing import List, Optional, Literal
from pydantic import BaseModel, ConfigDict, Field



class EvidenceItem(BaseModel):
    """
    A single evidence item that supports the output.
    - ref: Where it comes from (file name, table name, column name, etc.)
    - note: Short description of what the evidence is
    """
    model_config = ConfigDict(extra="forbid")

    ref: str = Field(..., min_length=1)
    note: str = Field(..., min_length=1)


class WarningsAck(BaseModel):
    """
    LLM must explicitly acknowledge warnings/limitations.
    - seen: whether the model read the warnings instruction
    - items: list of acknowledged warning points
    """
    model_config = ConfigDict(extra="forbid")

    seen: Literal[True] = Field(True)
    items: List[str] = Field(default_factory=list)


class LLMOutputBase(BaseModel):
    """
    Phase0: minimal strict base schema for any LLM outputs.

    Required fields:
    - assumptions: What the model assumed (must not hide assumptions)
    - evidence: What the model used as evidence (must not hallucinate sources)
    - warnings_ack: Acknowledgement of limitations / safety / uncertainty
    """
    model_config = ConfigDict(extra="forbid")

    assumptions: List[str] = Field(default_factory=list)
    evidence: List[EvidenceItem] = Field(default_factory=list)
    warnings_ack: WarningsAck
