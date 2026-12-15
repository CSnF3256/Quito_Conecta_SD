"""Black-box tests against the explicitly configured local Compose stack."""
import os
import secrets
import time
from uuid import uuid4

import httpx
import pytest

BASE = os.getenv("QC_TEST_URL")
JAEGER = os.getenv("QC_TEST_JAEGER_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="Configura QC_TEST_URL para la integración local")


def account_session(client):
    account = {"username":"test-"+uuid4().hex[:12], "password":uuid4().hex, "display_name":"Persona ficticia"}
    assert client.post("/v1/auth/register", json=account).status_code == 201
    login = client.post("/v1/auth/login", json={key: account[key] for key in ("username","password")})
    assert login.status_code == 200
    return {"Authorization": "Bearer "+login.json()["access_token"]}


def test_alert_inbox_persists_without_websocket():
    with httpx.Client(base_url=BASE, timeout=5, trust_env=False) as client:
        first, second = account_session(client), account_session(client)
        point = {"lat": -.27-secrets.randbelow(5000)/100000, "lon": -78.55-secrets.randbelow(5000)/100000}
        preferences = point | {"radius_m": 500, "categories": ["cierre_vial"]}
        assert client.put("/v1/alerts/preferences", json=preferences, headers=first).status_code == 200
        for headers in (first, second):
            payload = point | {"report_id": str(uuid4()), "category": "cierre_vial", "description": "Test de alertas ficticias"}
            assert client.post("/v1/reports", json=payload, headers=headers).status_code == 202
        for _ in range(24):
            result = client.get("/v1/alerts", headers=first)
            assert result.status_code == 200, result.text
            if result.json():
                alert, = result.json()
                break
            time.sleep(.25)
        else:
            pytest.fail("No se materializó la alerta guardada")
        assert alert["payload"]["users"] == 2 and alert["read_at"] is None
        assert client.get("/v1/alerts", headers=second).json() == []
        path = "/v1/alerts/" + alert["event_id"] + "/read"
        assert client.patch(path, headers=second).json() == {"updated":False}
        assert client.patch(path, headers=first).json() == {"updated":True}
        assert client.get("/v1/alerts", headers=first).json()[0]["read_at"] is not None
        assert client.delete("/v1/alerts/preferences", headers=first).json() == {"enabled":False}


def test_citizen_report_and_distributed_trace():
    with httpx.Client(base_url=BASE, timeout=5, trust_env=False) as client:
        account = {"username":"test-"+uuid4().hex[:12], "password":uuid4().hex, "display_name":"Persona ficticia"}
        assert client.get("/ready").status_code == 200
        assert "QuitoConecta" in client.get("/").text
        assert client.post("/v1/auth/register",json=account).status_code == 201
        assert client.post("/v1/auth/register",json=account).status_code == 409
        credentials = {key:account[key] for key in ("username","password")}
        assert client.post("/v1/auth/login",json=credentials | {"password":"incorrecta-1234"}).status_code == 401
        login = client.post("/v1/auth/login",json=credentials)
        assert login.status_code == 200, login.text
        headers = {"Authorization":"Bearer "+login.json()["access_token"]}
        assert client.get("/v1/me",headers=headers).json()["role"] == "citizen"
        report = dict(report_id=str(uuid4()), category="accidente", lat=-.2241, lon=-78.517, description="Prueba ficticia")
        trace_id = uuid4().hex
        accepted = client.post("/v1/reports",json=report,headers=headers | {
            "traceparent":f"00-{trace_id}-0123456789abcdef-01",
        })
        assert accepted.status_code == 202, accepted.text
        assert client.post("/v1/reports",json=report,headers=headers).json() == accepted.json()
        assert client.post("/v1/reports",json=report | {"description":"Modificado"},headers=headers).status_code == 409
        assert any(row["report_id"] == report["report_id"] for row in client.get("/v1/reports",headers=headers).json())
        assert client.patch("/v1/incidents/"+str(uuid4()),json={"status":"confirmed","expected_version":1},headers=headers).status_code == 403
        assert client.post("/v1/auth/logout",headers=headers).status_code == 204
        assert client.get("/v1/me",headers=headers).status_code == 401
        if JAEGER:
            required = {"qc-gateway","qc-reports","qc-incidents"}
            for _ in range(24):
                response = client.get(f"{JAEGER}/api/traces/{trace_id}")
                if response.status_code == 200 and response.json().get("data"):
                    entry = response.json()["data"][0]
                    processes = {process["serviceName"] for process in entry["processes"].values()}
                    names = {span["operationName"] for span in entry["spans"]}
                    if required <= processes and "amqp.process" in names:
                        break
                time.sleep(.5)
            else:
                pytest.fail(f"Sin traza distribuida correlacionada para {trace_id}")
