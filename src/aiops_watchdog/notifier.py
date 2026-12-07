"""Structured SLA escalation formatter and Cloud Logging / Webhook dispatch sinks."""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from typing import Any, Protocol, TextIO

import httpx
from pydantic import BaseModel, Field

from aiops_watchdog.models import AlertSeverity, EvaluationResult


class EscalationPayload(BaseModel):
    """Structured escalation notice dispatched on SLA warnings or breaches."""

    correlation_id: str
    service: str
    metric: str
    value: float
    threshold: float
    severity: AlertSeverity
    runbook_hint: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AlertSink(Protocol):
    """Protocol for pluggable escalation delivery destinations."""

    def send(self, payload: EscalationPayload) -> None:
        """Deliver a formatted SLA escalation payload."""


class StructuredLogSink:
    """Emits Cloud Logging-compatible structured JSON lines (severity=ERROR|WARNING)."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream if stream is not None else sys.stdout

    def send(self, payload: EscalationPayload) -> None:
        gcp_severity = "ERROR" if payload.severity == AlertSeverity.BREACH else "WARNING"
        entry = {
            "severity": gcp_severity,
            "event_type": "aiops_sla_escalation",
            "correlation_id": payload.correlation_id,
            "service": payload.service,
            "metric": payload.metric,
            "value": payload.value,
            "threshold": payload.threshold,
            "sla_status": payload.severity.value,
            "runbook_hint": payload.runbook_hint,
            "timestamp": payload.timestamp.isoformat(),
        }
        self._stream.write(json.dumps(entry) + "\n")
        self._stream.flush()


class WebhookSink:
    """Posts structured SLA escalation JSON to an external webhook URL."""

    def __init__(
        self,
        webhook_url: str,
        *,
        timeout: float = 5.0,
        client: Any | None = None,
    ) -> None:
        self._webhook_url = webhook_url
        self._timeout = timeout
        self._client = client if client is not None else httpx

    def send(self, payload: EscalationPayload) -> None:
        body = payload.model_dump(mode="json")
        response = self._client.post(self._webhook_url, json=body, timeout=self._timeout)
        response.raise_for_status()


class AlertDispatcher:
    """Formats EvaluationResults and forwards non-deduplicated alerts to the configured sink."""

    def __init__(self, sink: AlertSink) -> None:
        self._sink = sink

    def dispatch(self, result: EvaluationResult) -> EscalationPayload | None:
        """Dispatch an alert if should_notify is True; otherwise suppress cleanly."""
        if not result.should_notify or result.threshold is None:
            return None

        payload = EscalationPayload(
            correlation_id=result.correlation_id,
            service=result.service,
            metric=result.metric,
            value=result.value,
            threshold=result.threshold,
            severity=result.severity,
            runbook_hint=result.runbook_hint,
        )
        self._sink.send(payload)
        return payload


def create_default_sink(webhook_url: str | None = None) -> AlertSink:
    """Use WebhookSink when ALERT_WEBHOOK_URL is configured, else StructuredLogSink."""
    resolved = (os.getenv("ALERT_WEBHOOK_URL", "") if webhook_url is None else webhook_url).strip()
    if resolved:
        return WebhookSink(webhook_url=resolved)
    return StructuredLogSink()
