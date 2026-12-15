import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from threading import Event, Thread
from uuid import uuid4

import pika
import psycopg
from fastapi import Request
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb

EXCHANGE = "qc.events"
REPORTED = "qc.incident.reported.v1"
ALERT = "qc.alert.requested.v1"
QUEUES = {"qc.incidents": REPORTED, "qc.alerts": ALERT}
LOGGER = logging.getLogger("uvicorn.error")


def log(action, **fields):
    LOGGER.info(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "action": action, **fields}))


def database():
    return psycopg.connect(os.environ["QC_DATABASE_URL"], connect_timeout=2,
                           options="-c statement_timeout=2000 -c lock_timeout=1500")


async def database_error(request: Request, error: psycopg.Error) -> JSONResponse:
    log("database_unavailable", correlation_id=request.headers.get("x-correlation-id"),
        error=type(error).__name__)
    return JSONResponse({"detail": "PostgreSQL no está disponible"}, status_code=503)


def enqueue(db, producer, key, payload):
    event_id = str(uuid4())
    db.execute("INSERT INTO outbox (id, producer, routing_key, payload) VALUES (%s,%s,%s,%s)",
               (event_id, producer, key, Jsonb(dict(payload, event_id=event_id))))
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
    ch.basic_publish(exchange, key, json.dumps(payload).encode(),
                     pika.BasicProperties(delivery_mode=2, content_type="application/json",
                                          message_id=payload.get("event_id")),
                     mandatory=True)


def broker_loop(stop, operation):
    while not stop.is_set():
        connection = None
        try:
            connection = connect_broker()
            ch = channel(connection)
            while not stop.is_set():
                connection.process_data_events(time_limit=0)
                if not operation(ch):
                    stop.wait(0.15)
        except (pika.exceptions.AMQPError, psycopg.Error, OSError) as error:
            log("dependency_unavailable", error=type(error).__name__)
            stop.wait(0.5)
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
        return True
    return step


def consumer(queue, handle):
    def step(ch):
        delivery, properties, body = ch.basic_get(queue, auto_ack=False)
        if delivery is None:
            return False
        try:
            handle(json.loads(body))
        except (ValueError, TypeError, KeyError) as error:
            event_id = properties.message_id or str(uuid4())
            publish(ch, "", "qc.invalid", {"event_id": event_id, "queue": queue,
                                          "error": type(error).__name__})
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
