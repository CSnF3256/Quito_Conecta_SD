from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from quitoconecta.alerts import Location, distance
from quitoconecta.contracts import Report, service
from quitoconecta.incidents import confidence
from quitoconecta.resilience import Circuit, RateLimit
from quitoconecta.runtime import publish


def test_circuit_only_allows_one_recovery_probe():
    time = [0]
    circuit = Circuit(threshold=2, cooldown=4, now=lambda: time[0])
    for _ in range(2):
        circuit.acquire()
        circuit.finish(True)
    with pytest.raises(HTTPException, match="recuperación"):
        circuit.acquire()
    time[0] = 4
    circuit.acquire()
    with pytest.raises(HTTPException, match="recuperación"):
        circuit.acquire()
    circuit.finish(False)
    circuit.acquire()
    assert not circuit.probe


def test_confidence_and_proximity():
    assert [confidence(n,"open") for n in (1,2,3)] == ["inicial","media","alta"]
    assert confidence(1,"confirmed") == "alta"
    assert confidence(5,"dismissed") == "descartada"
    quito = Location(lat=-.1873,lon=-78.4872)
    assert distance(quito, Location(lat=-.189,lon=-78.4872)) < 1000
    assert distance(quito, Location(lat=-.211,lon=-78.4872)) > 1000


def test_validation_and_limit():
    app = service("test")
    app.add_middleware(RateLimit)

    @app.post("/v1/reports")
    def accept(report: Report):
        return {"id": report.report_id}

    with TestClient(app) as client:
        assert client.post("/v1/reports", json={"lat":91}).status_code == 422
        for _ in range(29):
            client.post("/v1/reports", json={})
        assert client.post("/v1/reports", json={}).status_code == 429


def test_amqp_publisher_transfers_w3c_context():
    provider = TracerProvider()
    tracer = provider.get_tracer("test")
    captured = {}
    channel = SimpleNamespace(basic_publish=lambda *args, **kwargs: captured.update(headers=args[3].headers, body=args[2]))
    trace_id = "0123456789abcdef0123456789abcdef"
    parent = f"00-{trace_id}-0123456789abcdef-01"
    original = trace.get_tracer_provider()
    # The production proxy delegates to the process provider. This test replaces
    # only the module tracer, keeping global SDK state untouched.
    from quitoconecta import runtime
    from unittest.mock import patch
    with patch.object(runtime, "TRACER", tracer):
        publish(channel,"qc.events","qc.test",{"event_id":"abc","trace_context":{"traceparent":parent}})
    assert captured["headers"]["traceparent"].split("-")[1] == trace_id
    assert b"trace_context" not in captured["body"]
    assert trace.get_tracer_provider() is original
    provider.shutdown()
