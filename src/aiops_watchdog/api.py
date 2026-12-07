"""FastAPI worker handling GCP Pub/Sub push envelopes and direct SLA evaluation."""

from __future__ import annotations

import base64
import binascii
import json
import os

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, ValidationError

from aiops_watchdog.evaluator import SlaEvaluator, UnsupportedMetricError
from aiops_watchdog.models import AlertSeverity, TelemetryEvent
from aiops_watchdog.notifier import AlertDispatcher, EscalationPayload, create_default_sink


class PubSubMessage(BaseModel):
    """Pub/Sub push message wrapper carrying base64-encoded JSON telemetry."""

    data: str
    messageId: str | None = None
    publishTime: str | None = None


class PubSubPushEnvelope(BaseModel):
    """Standard GCP Pub/Sub HTTP push request body."""

    message: PubSubMessage
    subscription: str | None = None


class HealthResponse(BaseModel):
    """Health check payload consumed by Cloud Run startup probes."""

    status: str
    rule_count: int


class EvaluateResponse(BaseModel):
    """Outcome returned to Pub/Sub push or direct telemetry callers."""

    correlation_id: str
    service: str
    metric: str
    severity: AlertSeverity
    dispatched: bool
    deduplicated: bool
    escalation: EscalationPayload | None = None


def _decode_pubsub_telemetry(envelope: PubSubPushEnvelope) -> TelemetryEvent:
    try:
        raw_bytes = base64.b64decode(envelope.message.data, validate=True)
        decoded = json.loads(raw_bytes.decode("utf-8"))
        return TelemetryEvent.model_validate(decoded)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed Pub/Sub telemetry payload: {exc}",
        ) from exc


def create_app(
    *,
    evaluator: SlaEvaluator | None = None,
    dispatcher: AlertDispatcher | None = None,
) -> FastAPI:
    """Construct the AIOps SLA Watchdog FastAPI app with injectable seams."""
    cooldown = float(os.getenv("COOLDOWN_SECONDS", "300"))
    resolved_evaluator = (
        evaluator if evaluator is not None else SlaEvaluator(cooldown_seconds=cooldown)
    )
    resolved_dispatcher = (
        dispatcher if dispatcher is not None else AlertDispatcher(sink=create_default_sink())
    )

    app = FastAPI(
        title="GCP AIOps Platform Kit — SLA Watchdog",
        version="0.1.0",
        description="Cloud Run Pub/Sub worker for SLA evaluation and structured escalation.",
    )

    def _process(event: TelemetryEvent) -> EvaluateResponse:
        try:
            result = resolved_evaluator.evaluate(event)
        except UnsupportedMetricError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
            ) from exc

        escalation = resolved_dispatcher.dispatch(result)
        return EvaluateResponse(
            correlation_id=result.correlation_id,
            service=result.service,
            metric=result.metric,
            severity=result.severity,
            dispatched=escalation is not None,
            deduplicated=result.deduplicated,
            escalation=escalation,
        )

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok", rule_count=resolved_evaluator.rule_count)

    @app.post("/pubsub/push", response_model=EvaluateResponse)
    def pubsub_push(envelope: PubSubPushEnvelope) -> EvaluateResponse:
        event = _decode_pubsub_telemetry(envelope)
        return _process(event)

    @app.post("/api/evaluate", response_model=EvaluateResponse)
    def direct_evaluate(event: TelemetryEvent) -> EvaluateResponse:
        return _process(event)

    return app


app = create_app()
