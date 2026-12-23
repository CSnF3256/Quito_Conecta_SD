import asyncio
import time
import jwt
import psycopg
from contextlib import asynccontextmanager
from math import asin, cos, radians, sin, sqrt
from uuid import UUID
from typing import Literal

from fastapi import WebSocket, WebSocketDisconnect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .auth import Identity, decode_token
from .contracts import service
from .runtime import consumer, database, database_error, log, workers

app = service("Alerts")
app.add_exception_handler(psycopg.Error, database_error)
clients = {}
loop = None


class Location(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Subscription(Location):
    radius_m: int = Field(default=1000, ge=100, le=5000)
    categories: set[Literal["arbol_caido", "accidente", "cierre_vial"]] = Field(default_factory=set)


@app.put("/internal/v1/alerts/preferences")
def preferences(subscription: Subscription, identity: Identity):
    with database() as db:
        db.execute("""
            INSERT INTO notifications.preferences (subject,location,radius_m,categories)
            VALUES (%s,ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography,%s,%s)
            ON CONFLICT (subject) DO UPDATE SET location=EXCLUDED.location,
                radius_m=EXCLUDED.radius_m,categories=EXCLUDED.categories
        """, (identity.subject, subscription.lon, subscription.lat, subscription.radius_m, sorted(subscription.categories)))
    return {"enabled": True}


@app.delete("/internal/v1/alerts/preferences")
def unsubscribe(identity: Identity):
    with database() as db:
        db.execute("DELETE FROM notifications.preferences WHERE subject=%s", (identity.subject,))
    return {"enabled": False}


@app.get("/internal/v1/alerts")
def inbox(identity: Identity):
    with database() as db, db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("""
            SELECT event_id,payload,received_at,read_at FROM notifications.inbox
            WHERE subject=%s ORDER BY received_at DESC LIMIT 100
        """, (identity.subject,)).fetchall()


@app.patch("/internal/v1/alerts/{event_id}/read")
def mark_read(event_id: UUID, identity: Identity):
    with database() as db:
        result = db.execute("""
            UPDATE notifications.inbox SET read_at=COALESCE(read_at,clock_timestamp())
            WHERE subject=%s AND event_id=%s
        """, (identity.subject,event_id))
    return {"updated": result.rowcount == 1}


def distance(a, b):
    dlat = radians(b.lat - a.lat)
    dlon = radians(b.lon - a.lon)
    value = sin(dlat / 2) ** 2 + cos(radians(a.lat)) * cos(radians(b.lat)) * sin(dlon / 2) ** 2
    return 12_742_000 * asin(sqrt(min(1, value)))


async def notify(event, location):
    for subscription, queue in tuple(clients.values()):
        if (distance(subscription, location) < subscription.radius_m
                and (not subscription.categories or event.get("category") in subscription.categories)
                and not queue.full()):
            queue.put_nowait(event)
    log("alert_dispatched", correlation_id=event["correlation_id"], event_id=event["event_id"])


def handle(event):
    if not isinstance(event, dict):
        raise ValueError("Invalid alert")
    location = Location.model_validate(event)
    event_id = UUID(event["event_id"])
    UUID(event["correlation_id"])
    if event["category"] not in ("accidente", "arbol_caido", "cierre_vial"):
        raise ValueError("Categoría de alerta inválida")
    with database() as db:
        db.execute("""
            INSERT INTO notifications.inbox (subject,event_id,payload)
            SELECT subject,%s,%s FROM notifications.preferences
            WHERE ST_DWithin(location,ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography,radius_m)
              AND (cardinality(categories)=0 OR %s=ANY(categories))
            ON CONFLICT DO NOTHING
        """, (event_id, Jsonb(event), location.lon, location.lat, event["category"]))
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
        claims = decode_token(hello["token"])
        clients[socket] = (Subscription.model_validate(hello), queue)
        await socket.send_json({"type": "subscribed"})
        seen = set()
        while True:
            receive = asyncio.create_task(socket.receive())
            alert = asyncio.create_task(queue.get())
            try:
                async with asyncio.timeout(min(60, max(0, claims["exp"] - time.time()))):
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
