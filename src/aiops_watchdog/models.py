"""Domain models for GCP AIOps telemetry and SLA evaluation."""

from enum import StrEnum

from pydantic import BaseModel, Field


class AlertSeverity(StrEnum):
    """Escalation levels produced by SLA threshold evaluation."""

    OK = "OK"
    WARNING = "WARNING"
    BREACH = "BREACH"


class TelemetryEvent(BaseModel):
    """Normalized metric event received from Pub/Sub push or direct HTTP ingestion."""

    correlation_id: str = Field(min_length=1, max_length=120)
    service: str = Field(min_length=2, max_length=80)
    metric: str = Field(min_length=2, max_length=80)
    value: float
    region: str = Field(default="asia-southeast1", max_length=60)


class SlaRule(BaseModel):
    """Configured threshold policy and runbook guidance for a telemetry metric."""

    metric: str
    warning_threshold: float
    breach_threshold: float
    runbook_hint: str


class EvaluationResult(BaseModel):
    """Outcome of evaluating a telemetry reading against SLA thresholds and cooldowns."""

    correlation_id: str
    service: str
    metric: str
    value: float
    threshold: float | None = None
    severity: AlertSeverity
    should_notify: bool
    deduplicated: bool
    runbook_hint: str
