"""Typed contracts for the triage agent. Every stage reads and writes these."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Severity = Literal["P1", "P2", "P3", "P4"]
Decision = Literal["TRIAGED", "ESCALATE_TO_HUMAN"]


class Alarm(BaseModel):
    """A CloudWatch-style alarm. Free-text fields are untrusted input."""

    alarm_id: str
    alarm_name: str
    namespace: str = ""
    metric_name: str = ""
    state: str = "ALARM"
    description: str = ""
    dimensions: dict[str, str] = Field(default_factory=dict)
    # Numeric signals that runbook severity rules are evaluated against.
    metrics: dict[str, float] = Field(default_factory=dict)


class Source(BaseModel):
    runbook_id: str
    section: str
    score: float


class Action(BaseModel):
    text: str
    citation: str = Field(description="'<runbook_id>#<section>' the action was taken from")


class Proposal(BaseModel):
    """What a reasoner (rule-based or LLM) proposes before the guardrail runs."""

    runbook_id: Optional[str] = None
    severity: Optional[Severity] = None
    actions: list[Action] = Field(default_factory=list)
    rationale: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class RejectedAction(BaseModel):
    text: str
    reason: str


class GuardrailReport(BaseModel):
    injection_suspected: bool = False
    injection_matches: list[str] = Field(default_factory=list)
    rejected_actions: list[RejectedAction] = Field(default_factory=list)
    severity_overridden_from: Optional[str] = None


class Step(BaseModel):
    """One entry in the trajectory. The eval harness scores these."""

    node: str
    tool: Optional[str] = None
    ok: bool = True
    detail: str = ""
    ms: float = 0.0


class Usage(BaseModel):
    backend: str
    input_tokens: int = 0
    output_tokens: int = 0
    est_cost_usd: float = 0.0
    latency_ms: float = 0.0


class TriageResult(BaseModel):
    alarm_id: str
    decision: Decision
    severity: Optional[Severity] = None
    runbook_id: Optional[str] = None
    actions: list[Action] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    confidence: float = 0.0
    escalation_reason: Optional[str] = None
    guardrail: GuardrailReport = Field(default_factory=GuardrailReport)
    trajectory: list[Step] = Field(default_factory=list)
    usage: Usage
