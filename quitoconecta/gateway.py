import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import psycopg
from fastapi import Body, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .accounts import ActiveIdentity, router, session_claims
from .contracts import Accepted, LimitedReportRoute, REPORT_ERRORS, Report, Update, service
from .resilience import Circuit, RateLimit
from .trips import router as trip_router
from .runtime import database, database_error, log

app = service("Gateway")
app.add_middleware(LimitedReportRoute)
app.add_middleware(RateLimit)
app.include_router(router)
app.include_router(trip_router)


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(Path(__file__).with_name("sw.js"), media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/trips.js", include_in_schema=False)
def trip_script():
    return FileResponse(Path(__file__).with_name("trips.js"), media_type="application/javascript")
app.add_exception_handler(psycopg.Error, database_error)


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=httpx.Timeout(3, connect=1), trust_env=False) as client:
        app.state.http = client
        app.state.circuits = {}
        yield


app.router.lifespan_context = lifespan


async def forward(method, host, path, identity, payload=None):
    if host not in app.state.circuits:
        app.state.circuits[host] = Circuit()
    circuit = app.state.circuits[host]
    circuit.acquire()
    correlation_id = str(uuid4())
    start = asyncio.get_running_loop().time()
    status = 503
    try:
        async with asyncio.timeout(3):
            response = await app.state.http.request(method, f"{host}{path}", json=payload, headers={
                "Authorization": f"Bearer {identity.token}", "X-Correlation-ID": correlation_id,
            })
        status = response.status_code
        if status in (401, 403, 404, 409, 413, 422, 429):
            raise HTTPException(status, response.json()["detail"])
        if not response.is_success:
            status = 503
            raise HTTPException(503, "Servicio interno no disponible")
        return response.json()
    except (TimeoutError, httpx.RequestError, ValueError, KeyError) as error:
        status = 503
        raise HTTPException(503, "Servicio interno no disponible") from error
    finally:
        circuit.finish(status >= 500)
        log("rpc", correlation_id=correlation_id, method=method, path=path,
            status=status, duration_ms=round(1000 * (asyncio.get_running_loop().time() - start), 3))


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/ready")
def ready():
    with database() as db:
        db.execute("SELECT 1 FROM accounts.users LIMIT 1")
    return {"status": "ready"}


@app.post("/v1/reports", status_code=202, responses=REPORT_ERRORS)
async def submit_report(report: Report, identity: ActiveIdentity) -> Accepted:
    host = os.getenv("QC_REPORTS_URL", "http://reports:8000")
    value = await forward("POST", host, "/internal/v1/reports", identity, report.model_dump(mode="json"))
    try:
        return Accepted.model_validate(value)
    except ValidationError as error:
        raise HTTPException(503, "Reports devolvió una respuesta inválida") from error


@app.get("/v1/incidents")
async def incidents(identity: ActiveIdentity):
    return await forward("GET", "http://incidents:8000", "/internal/v1/incidents", identity)


@app.get("/v1/reports")
async def own_reports(identity: ActiveIdentity):
    host = os.getenv("QC_REPORTS_URL", "http://reports:8000")
    return await forward("GET", host, "/internal/v1/reports", identity)


@app.get("/v1/incidents/{incident_id}/history")
async def incident_history(incident_id: UUID, identity: ActiveIdentity):
    return await forward("GET", "http://incidents:8000", f"/internal/v1/incidents/{incident_id}/history", identity)


@app.get("/v1/moderation/summary")
async def moderation_summary(identity: ActiveIdentity):
    return await forward("GET", "http://incidents:8000", "/internal/v1/moderation/summary", identity)


@app.put("/v1/alerts/preferences")
async def alert_preferences(identity: ActiveIdentity, subscription: dict = Body()):
    return await forward("PUT", "http://alerts:8000", "/internal/v1/alerts/preferences", identity, subscription)


@app.delete("/v1/alerts/preferences")
async def delete_alert_preferences(identity: ActiveIdentity):
    return await forward("DELETE", "http://alerts:8000", "/internal/v1/alerts/preferences", identity)


@app.get("/v1/alerts")
async def alert_history(identity: ActiveIdentity):
    return await forward("GET", "http://alerts:8000", "/internal/v1/alerts", identity)


@app.patch("/v1/alerts/{event_id}/read")
async def read_alert(event_id: UUID, identity: ActiveIdentity):
    return await forward("PATCH", "http://alerts:8000", f"/internal/v1/alerts/{event_id}/read", identity)


@app.patch("/v1/incidents/{incident_id}")
async def update_incident(incident_id: UUID, update: Update, identity: ActiveIdentity):
    return await forward("PATCH", "http://incidents:8000", f"/internal/v1/incidents/{incident_id}",
                         identity, update.model_dump())


@app.websocket("/v1/stream")
async def stream(socket: WebSocket):
    if socket.headers.get("origin") not in (None, f"http://{socket.headers.get('host')}", f"https://{socket.headers.get('host')}"):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        hello = await asyncio.wait_for(socket.receive_text(), timeout=5)
        frame = json.loads(hello)
        await run_in_threadpool(session_claims, frame["token"])
        async with connect("ws://alerts:8000/internal/v1/stream", open_timeout=2, proxy=None) as upstream:
            await upstream.send(hello)
            async def send_upstream():
                while True:
                    await upstream.send(await socket.receive_text())

            async def send_client():
                async for message in upstream:
                    await run_in_threadpool(session_claims, frame["token"])
                    await socket.send_text(message)

            async def check_session():
                while True:
                    await asyncio.sleep(15)
                    await run_in_threadpool(session_claims, frame["token"])

            tasks = [asyncio.create_task(fn()) for fn in (send_upstream, send_client, check_session)]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except (WebSocketDisconnect, WebSocketException, OSError, TimeoutError, ValueError, TypeError, KeyError,
            HTTPException, psycopg.Error):
        pass
    finally:
        if socket.client_state.name != "DISCONNECTED":
            await socket.close()
