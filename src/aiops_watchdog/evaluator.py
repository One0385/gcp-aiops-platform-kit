"""SLA threshold evaluation with time-windowed alert deduplication."""

from __future__ import annotations

import time
from collections.abc import Callable
from threading import Lock

from aiops_watchdog.models import AlertSeverity, EvaluationResult, SlaRule, TelemetryEvent


class UnsupportedMetricError(Exception):
    """Raised when incoming telemetry references a metric without a configured SLA rule."""


def default_sla_rules() -> list[SlaRule]:
    """Return synthetic default SLA policies for reference Cloud Run services."""
    return [
        SlaRule(
            metric="auth_latency_ms",
            warning_threshold=300.0,
            breach_threshold=400.0,
            runbook_hint="Switch radius-edge-gateway directory pool to low-latency replica.",
        ),
        SlaRule(
            metric="pool_saturation_pct",
            warning_threshold=75.0,
            breach_threshold=90.0,
            runbook_hint="Route burst workers via PgBouncer pool and cap per-instance pool_size.",
        ),
        SlaRule(
            metric="http_5xx_rate_pct",
            warning_threshold=1.0,
            breach_threshold=2.5,
            runbook_hint="Inspect gateway keep-alive timeout vs upstream pod health.",
        ),
        SlaRule(
            metric="dlq_depth",
            warning_threshold=250.0,
            breach_threshold=500.0,
            runbook_hint="Check Pub/Sub consumer schema compatibility before replaying DLQ.",
        ),
    ]


class SlaEvaluator:
    """Evaluates telemetry events and suppresses duplicate alerts inside cooldown windows."""

    def __init__(
        self,
        *,
        rules: list[SlaRule] | None = None,
        cooldown_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        resolved_rules = rules if rules is not None else default_sla_rules()
        self._rules: dict[str, SlaRule] = {rule.metric: rule for rule in resolved_rules}
        self._cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._lock = Lock()
        self._last_alerted: dict[tuple[str, str], float] = {}

    @property
    def rule_count(self) -> int:
        """Return number of active SLA metric rules."""
        return len(self._rules)

    def evaluate(self, event: TelemetryEvent) -> EvaluationResult:
        """Classify a reading into OK/WARNING/BREACH and apply per-key deduplication."""
        rule = self._rules.get(event.metric)
        if rule is None:
            raise UnsupportedMetricError(f"No SLA rule configured for metric '{event.metric}'.")

        if event.value >= rule.breach_threshold:
            severity = AlertSeverity.BREACH
            threshold: float | None = rule.breach_threshold
        elif event.value >= rule.warning_threshold:
            severity = AlertSeverity.WARNING
            threshold = rule.warning_threshold
        else:
            return EvaluationResult(
                correlation_id=event.correlation_id,
                service=event.service,
                metric=event.metric,
                value=event.value,
                threshold=None,
                severity=AlertSeverity.OK,
                should_notify=False,
                deduplicated=False,
                runbook_hint=rule.runbook_hint,
            )

        dedup_key = (event.service, event.metric)
        now = self._clock()
        with self._lock:
            previous = self._last_alerted.get(dedup_key)
            if previous is not None and (now - previous) < self._cooldown_seconds:
                return EvaluationResult(
                    correlation_id=event.correlation_id,
                    service=event.service,
                    metric=event.metric,
                    value=event.value,
                    threshold=threshold,
                    severity=severity,
                    should_notify=False,
                    deduplicated=True,
                    runbook_hint=rule.runbook_hint,
                )
            self._last_alerted[dedup_key] = now

        return EvaluationResult(
            correlation_id=event.correlation_id,
            service=event.service,
            metric=event.metric,
            value=event.value,
            threshold=threshold,
            severity=severity,
            should_notify=True,
            deduplicated=False,
            runbook_hint=rule.runbook_hint,
        )
