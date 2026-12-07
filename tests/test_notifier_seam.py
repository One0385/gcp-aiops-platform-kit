import json
from io import StringIO

from aiops_watchdog.models import AlertSeverity, EvaluationResult
from aiops_watchdog.notifier import (
    AlertDispatcher,
    EscalationPayload,
    StructuredLogSink,
    WebhookSink,
)


def _sample_result(*, severity: AlertSeverity, should_notify: bool) -> EvaluationResult:
    return EvaluationResult(
        correlation_id="evt-500",
        service="cloud-sql-pool",
        metric="pool_saturation_pct",
        value=93.5,
        threshold=90.0,
        severity=severity,
        should_notify=should_notify,
        deduplicated=not should_notify and severity != AlertSeverity.OK,
        runbook_hint="Route burst workers via PgBouncer pool.",
    )


def test_dispatcher_skips_suppressed_or_ok_results() -> None:
    sent: list[EscalationPayload] = []

    class StubSink:
        def send(self, payload: EscalationPayload) -> None:
            sent.append(payload)

    dispatcher = AlertDispatcher(sink=StubSink())
    suppressed = dispatcher.dispatch(
        _sample_result(severity=AlertSeverity.BREACH, should_notify=False)
    )
    ok_res = dispatcher.dispatch(_sample_result(severity=AlertSeverity.OK, should_notify=False))
    assert suppressed is None
    assert ok_res is None
    assert sent == []


def test_dispatcher_builds_structured_escalation_and_calls_sink() -> None:
    sent: list[EscalationPayload] = []

    class StubSink:
        def send(self, payload: EscalationPayload) -> None:
            sent.append(payload)

    dispatcher = AlertDispatcher(sink=StubSink())
    dispatched = dispatcher.dispatch(
        _sample_result(severity=AlertSeverity.BREACH, should_notify=True)
    )

    assert dispatched is not None
    assert len(sent) == 1
    assert sent[0].correlation_id == "evt-500"
    assert sent[0].service == "cloud-sql-pool"
    assert sent[0].metric == "pool_saturation_pct"
    assert sent[0].value == 93.5
    assert sent[0].threshold == 90.0
    assert sent[0].severity == AlertSeverity.BREACH
    assert "PgBouncer" in sent[0].runbook_hint


def test_structured_log_sink_emits_gcp_cloud_logging_severity_json() -> None:
    buf = StringIO()
    sink = StructuredLogSink(stream=buf)

    breach = AlertDispatcher(sink=sink).dispatch(
        _sample_result(severity=AlertSeverity.BREACH, should_notify=True)
    )
    assert breach is not None

    warning = AlertDispatcher(sink=sink).dispatch(
        _sample_result(severity=AlertSeverity.WARNING, should_notify=True)
    )
    assert warning is not None

    lines = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
    assert len(lines) == 2
    assert lines[0]["severity"] == "ERROR"
    assert lines[0]["service"] == "cloud-sql-pool"
    assert lines[0]["correlation_id"] == "evt-500"
    assert lines[1]["severity"] == "WARNING"


def test_webhook_sink_posts_json_via_injected_http_client() -> None:
    posted: list[tuple[str, dict]] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

    class FakeHttpClient:
        def post(self, url: str, *, json: dict, timeout: float) -> FakeResponse:
            posted.append((url, json))
            return FakeResponse()

    sink = WebhookSink(webhook_url="https://alerts.example.invalid/hook", client=FakeHttpClient())
    dispatcher = AlertDispatcher(sink=sink)
    dispatcher.dispatch(_sample_result(severity=AlertSeverity.BREACH, should_notify=True))

    assert len(posted) == 1
    url, body = posted[0]
    assert url == "https://alerts.example.invalid/hook"
    assert body["service"] == "cloud-sql-pool"
    assert body["severity"] == "BREACH"
