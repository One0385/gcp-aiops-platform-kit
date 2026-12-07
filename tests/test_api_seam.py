import base64
import json

from fastapi.testclient import TestClient

from aiops_watchdog.api import create_app
from aiops_watchdog.evaluator import SlaEvaluator
from aiops_watchdog.notifier import AlertDispatcher, EscalationPayload


def _make_client() -> tuple[TestClient, list[EscalationPayload]]:
    dispatched: list[EscalationPayload] = []

    class CaptureSink:
        def send(self, payload: EscalationPayload) -> None:
            dispatched.append(payload)

    evaluator = SlaEvaluator(cooldown_seconds=300, clock=lambda: 1000.0)
    dispatcher = AlertDispatcher(sink=CaptureSink())
    app = create_app(evaluator=evaluator, dispatcher=dispatcher)
    return TestClient(app), dispatched


def _pubsub_envelope(payload: dict) -> dict:
    encoded = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    return {
        "message": {
            "data": encoded,
            "messageId": "msg-123",
            "publishTime": "2026-12-08T00:00:00Z",
        },
        "subscription": "projects/demo/subscriptions/watchdog-push",
    }


def test_health_reports_ok_and_active_rule_count() -> None:
    client, _ = _make_client()

    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["rule_count"] == 4


def test_pubsub_push_evaluates_dispatches_once_and_deduplicates_repeat() -> None:
    client, dispatched = _make_client()
    telemetry = {
        "correlation_id": "evt-pub-1",
        "service": "radius-edge-gateway",
        "metric": "auth_latency_ms",
        "value": 510.0,
        "region": "asia-southeast1",
    }

    first = client.post("/pubsub/push", json=_pubsub_envelope(telemetry))
    assert first.status_code == 200
    assert first.json()["severity"] == "BREACH"
    assert first.json()["dispatched"] is True
    assert first.json()["deduplicated"] is False
    assert len(dispatched) == 1

    second = client.post(
        "/pubsub/push",
        json=_pubsub_envelope({**telemetry, "correlation_id": "evt-pub-2"}),
    )
    assert second.status_code == 200
    assert second.json()["severity"] == "BREACH"
    assert second.json()["dispatched"] is False
    assert second.json()["deduplicated"] is True
    assert len(dispatched) == 1


def test_pubsub_push_rejects_malformed_base64_or_json() -> None:
    client, _ = _make_client()

    bad_b64 = client.post("/pubsub/push", json={"message": {"data": "%%%not-base64%%%"}})
    assert bad_b64.status_code == 400

    bad_json_b64 = base64.b64encode(b"{invalid json").decode("ascii")
    bad_json = client.post("/pubsub/push", json={"message": {"data": bad_json_b64}})
    assert bad_json.status_code == 400


def test_direct_evaluate_endpoint_processes_telemetry_and_rejects_unknown_metric() -> None:
    client, dispatched = _make_client()

    ok_resp = client.post(
        "/api/evaluate",
        json={
            "correlation_id": "evt-dir-1",
            "service": "payflow-gateway",
            "metric": "http_5xx_rate_pct",
            "value": 3.1,
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["severity"] == "BREACH"
    assert ok_resp.json()["dispatched"] is True
    assert len(dispatched) == 1

    unknown_resp = client.post(
        "/api/evaluate",
        json={
            "correlation_id": "evt-dir-2",
            "service": "payflow-gateway",
            "metric": "nonexistent_metric",
            "value": 1.0,
        },
    )
    assert unknown_resp.status_code == 422
