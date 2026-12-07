import pytest

from aiops_watchdog.evaluator import SlaEvaluator, UnsupportedMetricError
from aiops_watchdog.models import AlertSeverity, SlaRule, TelemetryEvent


def _make_evaluator(clock: callable) -> SlaEvaluator:
    rules = [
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
            runbook_hint="Scale PgBouncer pool or cap worker instances.",
        ),
    ]
    return SlaEvaluator(rules=rules, cooldown_seconds=300, clock=clock)


def test_normal_warning_and_breach_thresholds_classify_correctly() -> None:
    now = [1000.0]
    evaluator = _make_evaluator(clock=lambda: now[0])

    ok_res = evaluator.evaluate(
        TelemetryEvent(
            correlation_id="evt-1",
            service="radius-edge-gateway",
            metric="auth_latency_ms",
            value=180.0,
        )
    )
    assert ok_res.severity == AlertSeverity.OK
    assert ok_res.should_notify is False
    assert ok_res.deduplicated is False

    warn_res = evaluator.evaluate(
        TelemetryEvent(
            correlation_id="evt-2",
            service="radius-edge-gateway",
            metric="auth_latency_ms",
            value=325.0,
        )
    )
    assert warn_res.severity == AlertSeverity.WARNING
    assert warn_res.should_notify is True
    assert warn_res.threshold == 300.0

    now[0] = 1500.0
    breach_res = evaluator.evaluate(
        TelemetryEvent(
            correlation_id="evt-3",
            service="radius-edge-gateway",
            metric="auth_latency_ms",
            value=520.0,
        )
    )
    assert breach_res.severity == AlertSeverity.BREACH
    assert breach_res.should_notify is True
    assert breach_res.threshold == 400.0
    assert "PgBouncer" not in breach_res.runbook_hint
    assert "radius-edge-gateway" in breach_res.runbook_hint


def test_cooldown_deduplicates_repeated_breaches_until_window_expires() -> None:
    now = [2000.0]
    evaluator = _make_evaluator(clock=lambda: now[0])

    first = evaluator.evaluate(
        TelemetryEvent(
            correlation_id="evt-10",
            service="cloud-sql-pool",
            metric="pool_saturation_pct",
            value=93.0,
        )
    )
    assert first.severity == AlertSeverity.BREACH
    assert first.should_notify is True
    assert first.deduplicated is False

    now[0] = 2120.0
    second = evaluator.evaluate(
        TelemetryEvent(
            correlation_id="evt-11",
            service="cloud-sql-pool",
            metric="pool_saturation_pct",
            value=95.0,
        )
    )
    assert second.severity == AlertSeverity.BREACH
    assert second.should_notify is False
    assert second.deduplicated is True

    now[0] = 2305.0
    third = evaluator.evaluate(
        TelemetryEvent(
            correlation_id="evt-12",
            service="cloud-sql-pool",
            metric="pool_saturation_pct",
            value=94.0,
        )
    )
    assert third.severity == AlertSeverity.BREACH
    assert third.should_notify is True
    assert third.deduplicated is False


def test_unknown_metric_raises_unsupported_metric_error() -> None:
    evaluator = _make_evaluator(clock=lambda: 1000.0)

    with pytest.raises(UnsupportedMetricError):
        evaluator.evaluate(
            TelemetryEvent(
                correlation_id="evt-99",
                service="payflow-gateway",
                metric="unconfigured_counter",
                value=10.0,
            )
        )
