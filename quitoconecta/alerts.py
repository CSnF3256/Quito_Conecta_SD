import asyncio
import jwt
from contextlib import asynccontextmanager
from math import asin, cos, radians, sin, sqrt
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from .auth import decode_token
from .contracts import service
from .runtime import consumer, log, workers

app = service("Alerts")
clients = {}
loop = None


class Location(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


def distance(a, b):
    dlat = radians(b.lat - a.lat)
    dlon = radians(b.lon - a.lon)
    value = sin(dlat / 2) ** 2 + cos(radians(a.lat)) * cos(radians(b.lat)) * sin(dlon / 2) ** 2
    return 12_742_000 * asin(sqrt(min(1, value)))


async def notify(event, location):
    for subscription, queue in tuple(clients.values()):
        if distance(subscription, location) < 1000 and not queue.full():
            queue.put_nowait(event)
    log("alert_dispatched", correlation_id=event["correlation_id"], event_id=event["event_id"])


def handle(event):
    if not isinstance(event, dict):
        raise ValueError("Invalid alert")
    location = Location.model_validate(event)
    UUID(event["event_id"])
    UUID(event["correlation_id"])
    future = asyncio.run_coroutine_threadsafe(notify(event, location), loop)
    future.result(timeout=2)


@asynccontextmanager
async def lifespan(app):
    global loop
    loop = asyncio.get_running_loop()
    async with workers(consumer("qc.alerts", handle))(app):
        yield


app.router.lifespan_context = lifespan


@app.websocket("/internal/v1/stream")
async def stream(socket: WebSocket):
    await socket.accept()
    queue = asyncio.Queue(maxsize=32)
    try:
        hello = await asyncio.wait_for(socket.receive_json(), timeout=5)
        decode_token(hello["token"])
        clients[socket] = (Location.model_validate(hello), queue)
        await socket.send_json({"type": "subscribed"})
        seen = set()
        while True:
            receive = asyncio.create_task(socket.receive())
            alert = asyncio.create_task(queue.get())
            try:
                async with asyncio.timeout(60):
                    ready, _ = await asyncio.wait((receive, alert), return_when=asyncio.FIRST_COMPLETED)
                if receive in ready and receive.result()["type"] == "websocket.disconnect":
                    break
                if alert in ready and alert.result()["event_id"] not in seen:
                    event = alert.result()
                    if len(seen) >= 1024:
                        seen.clear()
                    seen.add(event["event_id"])
                    await socket.send_json(event)
            finally:
                for task in (receive, alert):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(receive, alert, return_exceptions=True)
    except (WebSocketDisconnect, TimeoutError, KeyError, ValueError, TypeError, jwt.InvalidTokenError):
        pass
    finally:
        clients.pop(socket, None)
        if socket.client_state.name != "DISCONNECTED":
            await socket.close()
