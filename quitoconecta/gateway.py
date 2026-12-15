import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import ValidationError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .auth import Identity
from .contracts import Accepted, LimitedReportRoute, REPORT_ERRORS, Report, service
from .incidents import Update
from .runtime import log

app = service("Gateway")
app.add_middleware(LimitedReportRoute)


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=httpx.Timeout(3, connect=1), trust_env=False) as client:
        app.state.http = client
        yield


app.router.lifespan_context = lifespan


async def forward(method, host, path, identity, payload=None):
    correlation_id = str(uuid4())
    start = asyncio.get_running_loop().time()
    status = 503
    try:
        async with asyncio.timeout(3):
            response = await app.state.http.request(method, f"{host}{path}", json=payload, headers={
                "Authorization": f"Bearer {identity.token}", "X-Correlation-ID": correlation_id,
            })
        status = response.status_code
        if status in (401, 403, 404, 409, 413, 422):
            raise HTTPException(status, response.json()["detail"])
        if not response.is_success:
            status = 503
            raise HTTPException(503, "Servicio interno no disponible")
        return response.json()
    except (TimeoutError, httpx.RequestError, ValueError, KeyError) as error:
        status = 503
        raise HTTPException(503, "Servicio interno no disponible") from error
    finally:
        log("rpc", correlation_id=correlation_id, method=method, path=path,
            status=status, duration_ms=round(1000 * (asyncio.get_running_loop().time() - start), 3))


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.post("/v1/reports", status_code=202, responses=REPORT_ERRORS)
async def submit_report(report: Report, identity: Identity) -> Accepted:
    host = os.getenv("QC_REPORTS_URL", "http://reports:8000")
    value = await forward("POST", host, "/internal/v1/reports", identity, report.model_dump(mode="json"))
    try:
        return Accepted.model_validate(value)
    except ValidationError as error:
        raise HTTPException(503, "Reports devolvió una respuesta inválida") from error


@app.get("/v1/incidents")
async def incidents(identity: Identity):
    return await forward("GET", "http://incidents:8000", "/internal/v1/incidents", identity)


@app.patch("/v1/incidents/{incident_id}")
async def update_incident(incident_id: UUID, update: Update, identity: Identity):
    return await forward("PATCH", "http://incidents:8000", f"/internal/v1/incidents/{incident_id}",
                         identity, update.model_dump())


@app.websocket("/v1/stream")
async def stream(socket: WebSocket):
    await socket.accept()
    try:
        async with connect("ws://alerts:8000/internal/v1/stream", open_timeout=2, proxy=None) as upstream:
            async def send_upstream():
                while True:
                    await upstream.send(await socket.receive_text())

            async def send_client():
                async for message in upstream:
                    await socket.send_text(message)

            tasks = [asyncio.create_task(send_upstream()), asyncio.create_task(send_client())]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except (WebSocketDisconnect, WebSocketException, OSError, TimeoutError):
        pass
    finally:
        if socket.client_state.name != "DISCONNECTED":
            await socket.close()
