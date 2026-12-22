"""Prometheus metrics: the /metrics endpoint and what feeds it."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from prometheus_client import REGISTRY

from app.core import metrics
from app.llm.metrics import LLMMetricsCallback
from app.main import create_app
from app.services import audit_service
from tests.test_api import no_runtime


def value(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


@pytest.fixture
def client():
    with TestClient(create_app(no_runtime)) as test_client:
        yield test_client


def test_metrics_are_served_in_prometheus_format(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "nexora_build_info{" in response.text
    assert "nexora_db_pool_max_connections" in response.text


def requests_for(route: str) -> float:
    """Requests counted for a route, whatever their method and status."""

    return sum(
        sample.value
        for family in REGISTRY.collect()
        if family.name == "nexora_http_requests"
        for sample in family.samples
        if sample.name.endswith("_total") and sample.labels.get("route") == route
    )


def test_requests_are_counted_by_route_template_not_raw_path(client):
    route = "/api/v1/conversations/{conversation_id}/messages"
    before = requests_for(route)
    client.get(f"/api/v1/conversations/{uuid4()}/messages")
    client.get(f"/api/v1/conversations/{uuid4()}/messages")

    assert requests_for(route) - before == 2
    raw = [
        sample.labels["route"]
        for family in REGISTRY.collect()
        if family.name == "nexora_http_requests"
        for sample in family.samples
        if "/conversations/" in sample.labels.get("route", "") and "{" not in sample.labels["route"]
    ]
    assert raw == []


def test_unknown_paths_share_one_label(client):
    before = value("nexora_http_requests_total", method="GET", route="unmatched", status="404")
    client.get(f"/api/v1/no-such-{uuid4()}")
    after = value("nexora_http_requests_total", method="GET", route="unmatched", status="404")
    assert after - before == 1


def test_scrapes_are_not_counted_as_traffic(client):
    client.get("/metrics")
    body = client.get("/metrics").text
    assert 'route="/metrics"' not in body


def test_metrics_can_be_turned_off(monkeypatch):
    monkeypatch.setattr("app.main.settings.METRICS_ENABLED", False)
    with TestClient(create_app(no_runtime)) as client:
        assert client.get("/metrics").status_code == 404


def test_model_calls_are_timed_and_their_tokens_counted():
    labels = {"role": "test-role", "provider": "ollama", "model": "test-model"}
    callback = LLMMetricsCallback(**labels)
    run = uuid4()
    reply = AIMessage(
        "hi", usage_metadata={"input_tokens": 12, "output_tokens": 3, "total_tokens": 15}
    )

    callback.on_chat_model_start({}, [], run_id=run)
    callback.on_llm_new_token("h", run_id=run)
    callback.on_llm_new_token("i", run_id=run)
    callback.on_llm_end(LLMResult(generations=[[ChatGeneration(message=reply)]]), run_id=run)

    assert value("nexora_llm_requests_total", **labels, outcome="ok") == 1
    assert value("nexora_llm_request_duration_seconds_count", **labels) == 1
    # One first token per call, however many follow.
    assert value("nexora_llm_time_to_first_token_seconds_count", **labels) == 1
    assert value("nexora_llm_tokens_total", **labels, kind="input") == 12
    assert value("nexora_llm_tokens_total", **labels, kind="output") == 3


def test_model_errors_are_counted():
    labels = {"role": "test-error", "provider": "gemini", "model": "test-model"}
    callback = LLMMetricsCallback(**labels)
    run = uuid4()

    callback.on_chat_model_start({}, [], run_id=run)
    callback.on_llm_error(TimeoutError(), run_id=run)

    assert value("nexora_llm_requests_total", **labels, outcome="error") == 1
    assert value("nexora_llm_request_duration_seconds_count", **labels) == 1


def test_factory_models_report_their_role_and_provider():
    from app.llm.factory import get_llm

    model = get_llm("supervisor")
    callbacks = [
        callback
        for callback in getattr(model, "callbacks", None) or []
        if isinstance(callback, LLMMetricsCallback)
    ]
    assert callbacks
    assert callbacks[0].labels["role"] == "supervisor"
    assert callbacks[0].labels["provider"] == "ollama"


def test_audit_events_are_counted(monkeypatch):
    # The count is taken before the database write, which this skips.
    monkeypatch.setattr(audit_service, "SessionLocal", None)
    before = value("nexora_audit_events_total", action="login", status="failure")
    audit_service.record_event(action="login", status="failure", username="someone")
    after = value("nexora_audit_events_total", action="login", status="failure")
    assert after - before == 1


def test_db_pool_use_is_read_at_each_scrape():
    class Pool:
        in_use = 3

        def checkedout(self):
            return self.in_use

    pool = Pool()
    metrics.track_db_pool(pool)
    assert value("nexora_db_pool_checked_out_connections") == 3
    pool.in_use = 5
    assert value("nexora_db_pool_checked_out_connections") == 5


def test_known_series_start_at_zero_so_their_first_increase_counts(client):
    # Created when the app starts: a series that first appears at 1
    # hides that first event from increase() and the alerts.
    for name, labels in [
        ("nexora_chat_turns_total", {"outcome": "error"}),
        ("nexora_answer_feedback_total", {"rating": "down"}),
        ("nexora_answer_grounding_total", {"result": "flagged"}),
        ("nexora_guardrail_triggers_total", {"guardrail": "prompt_injection"}),
        ("nexora_tool_loop_stops_total", {"agent": "finance"}),
    ]:
        assert REGISTRY.get_sample_value(name, labels) is not None, (name, labels)


def test_every_guardrail_the_code_counts_is_created_at_zero():
    import re
    from pathlib import Path

    app_dir = Path(metrics.__file__).resolve().parents[1]
    used = {
        match
        for path in app_dir.rglob("*.py")
        for match in re.findall(
            r'GUARDRAIL_TRIGGERS\.labels\(guardrail="(\w+)"\)', path.read_text(encoding="utf-8")
        )
    }
    known = dict(metrics.FIXED_LABELS)[metrics.GUARDRAIL_TRIGGERS]
    assert used
    assert used <= set(known)
