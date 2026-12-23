import json
import logging
from pathlib import Path
from random import uniform
import os
from contextlib import asynccontextmanager, nullcontext
from datetime import datetime, timezone
from threading import Event, Thread
from uuid import uuid4

import pika
import psycopg
from fastapi import Request
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from opentelemetry.trace import SpanKind, get_current_span

from .telemetry import EVENTS, TRACE_CONTEXT, TRACER

EXCHANGE = "qc.events"
REPORTED = "qc.incident.reported.v1"
ALERT = "qc.alert.requested.v1"
QUEUES = {"qc.incidents": REPORTED, "qc.alerts": ALERT}
LOGGER = logging.getLogger("uvicorn.error")


def log(action, **fields):
    LOGGER.info(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "action": action, **fields}))


def database():
    span = (TRACER.start_as_current_span("postgres.connect", kind=SpanKind.CLIENT)
            if get_current_span().is_recording() else nullcontext())
    with span:
        secret = Path("/run/qc/password")
        credentials = {"password": secret.read_text().strip()} if secret.exists() else {}
        return psycopg.connect(os.environ["QC_DATABASE_URL"], connect_timeout=2, **credentials,
                               options="-c statement_timeout=2000 -c lock_timeout=1500")


async def database_error(request: Request, error: psycopg.Error) -> JSONResponse:
    log("database_unavailable", correlation_id=request.headers.get("x-correlation-id"),
        error=type(error).__name__)
    return JSONResponse({"detail": "PostgreSQL no está disponible"}, status_code=503)


def enqueue(db, producer, key, payload):
    event_id = str(uuid4())
    with TRACER.start_as_current_span("outbox.enqueue"):
        carrier = {}
        TRACE_CONTEXT.inject(carrier)
        db.execute("INSERT INTO outbox (id, producer, routing_key, payload) VALUES (%s,%s,%s,%s)",
                   (event_id, producer, key, Jsonb(dict(payload, event_id=event_id, trace_context=carrier))))
    return event_id


def connect_broker():
    params = pika.URLParameters(os.environ["QC_AMQP_URL"])
    params.heartbeat = 8
    params.socket_timeout = 2
    params.stack_timeout = 4
    params.blocked_connection_timeout = 3
    return pika.BlockingConnection(params)


def channel(connection):
    ch = connection.channel()
    ch.exchange_declare(EXCHANGE, "topic", durable=True)
    for queue, key in QUEUES.items():
        ch.queue_declare(queue, durable=True)
        ch.queue_bind(queue, EXCHANGE, key)
    ch.queue_declare("qc.invalid", durable=True)
    ch.confirm_delivery()
    return ch


def publish(ch, exchange, key, payload):
    parent = TRACE_CONTEXT.extract(payload.get("trace_context") or {})
    with TRACER.start_as_current_span("amqp.publish", context=parent, kind=SpanKind.PRODUCER,
                                      attributes={"messaging.destination.name": key}):
        headers = {}
        TRACE_CONTEXT.inject(headers)
        body = {name: value for name, value in payload.items() if name != "trace_context"}
        ch.basic_publish(exchange, key, json.dumps(body).encode(),
                         pika.BasicProperties(delivery_mode=2, content_type="application/json",
                                              message_id=payload.get("event_id"), headers=headers),
                         mandatory=True)


def broker_loop(stop, operation):
    delay = 0.5
    while not stop.is_set():
        connection = None
        try:
            connection = connect_broker()
            ch = channel(connection)
            while not stop.is_set():
                connection.process_data_events(time_limit=0)
                if not operation(ch):
                    stop.wait(0.15)
                delay = 0.5
        except (pika.exceptions.AMQPError, psycopg.Error, OSError) as error:
            log("dependency_unavailable", error=type(error).__name__)
            stop.wait(uniform(delay / 2, delay))
            delay = min(delay * 2, 8)
        finally:
            if connection is not None and connection.is_open:
                try:
                    connection.close()
                except pika.exceptions.AMQPError:
                    pass


def publisher(producer):
    def step(ch):
        with database() as db:
            row = db.execute("""
                SELECT id, routing_key, payload FROM outbox WHERE producer=%s
                ORDER BY created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
            """, (producer,)).fetchone()
            if row is None:
                return False
            event_id, key, payload = row
            publish(ch, EXCHANGE, key, payload)
            db.execute("DELETE FROM outbox WHERE id=%s", (event_id,))
        log("published", event_id=str(event_id), correlation_id=payload["correlation_id"], routing_key=key)
        EVENTS.labels("published").inc()
        return True
    return step


def consumer(queue, handle):
    def step(ch):
        delivery, properties, body = ch.basic_get(queue, auto_ack=False)
        if delivery is None:
            return False
        parent = TRACE_CONTEXT.extract(properties.headers or {})
        with TRACER.start_as_current_span("amqp.process", context=parent, kind=SpanKind.CONSUMER,
                                          attributes={"messaging.destination.name": queue}) as span:
            try:
                handle(json.loads(body))
                EVENTS.labels("processed").inc()
            except (ValueError, TypeError, KeyError) as error:
                span.set_attribute("error.type", type(error).__name__)
                event_id = properties.message_id or str(uuid4())
                publish(ch, "", "qc.invalid", {"event_id": event_id, "queue": queue,
                                              "error": type(error).__name__})
                EVENTS.labels("dead_letter").inc()
                log("dead_letter", event_id=event_id, queue=queue)
        ch.basic_ack(delivery.delivery_tag)
        return True
    return step


def workers(*operations):
    @asynccontextmanager
    async def lifespan(app):
        stop = Event()
        threads = [Thread(target=broker_loop, args=(stop, op), daemon=True) for op in operations]
        for thread in threads:
            thread.start()
        try:
            yield
        finally:
            stop.set()
    return lifespan
