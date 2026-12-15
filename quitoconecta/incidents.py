from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from .auth import Identity
from .contracts import Report, service
from .runtime import ALERT, consumer, database, database_error, enqueue, log, publisher, workers

app = service("Incidents")
app.add_exception_handler(psycopg.Error, database_error)
POINT = "ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography"


def ingest(event):
    report = Report.model_validate({key: event[key] for key in Report.model_fields})
    event_id = UUID(event["event_id"])
    correlation_id = str(UUID(event["correlation_id"]))
    observed = datetime.fromisoformat(event["observed_at"])
    user = event["user_id"]
    if observed.utcoffset() is None or not isinstance(user, str) or not user.strip():
        raise ValueError("Invalid report envelope")
    coords = (report.lon, report.lat)
    with database() as db:
        claimed = db.execute("""
            INSERT INTO processed_events VALUES ('incidents',%s) ON CONFLICT DO NOTHING RETURNING event_id
        """, (event_id,)).fetchone()
        if not claimed:
            log("duplicate", event_id=str(event_id), correlation_id=correlation_id)
            return
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (report.category,))
        if db.execute("SELECT 1 FROM incident_reports WHERE user_id=%s AND report_id=%s",
                      (user, report.report_id)).fetchone():
            return
        match = db.execute(f"""
            SELECT id FROM incidents
            WHERE category=%s AND status='open'
              AND observed_at BETWEEN %s - interval '30 minutes' AND %s + interval '30 minutes'
              AND ST_DWithin(location,{POINT},100)
            ORDER BY ST_Distance(location,{POINT}),id LIMIT 1 FOR UPDATE
        """, (report.category, observed, observed, *coords, *coords)).fetchone()
        incident_id = match[0] if match else uuid4()
        if not match:
            db.execute(f"INSERT INTO incidents (id,category,location,observed_at) VALUES (%s,%s,{POINT},%s)",
                       (incident_id, report.category, *coords, observed))
        known_user = db.execute("SELECT 1 FROM incident_reports WHERE incident_id=%s AND user_id=%s",
                                (incident_id, user)).fetchone()
        db.execute("INSERT INTO incident_reports VALUES (%s,%s,%s)", (user, report.report_id, incident_id))
        version, lon, lat = db.execute("""
            UPDATE incidents SET version=version+1 WHERE id=%s
            RETURNING version, ST_X(location::geometry), ST_Y(location::geometry)
        """, (incident_id,)).fetchone()
        count, = db.execute("SELECT count(DISTINCT user_id) FROM incident_reports WHERE incident_id=%s",
                            (incident_id,)).fetchone()
        if not known_user and count in (2, 3):
            enqueue(db, "incidents", ALERT, dict(
                correlation_id=correlation_id, incident_id=str(incident_id), lat=lat, lon=lon,
                category=report.category, users=count, version=version,
            ))
    log("merged", correlation_id=correlation_id, report_id=str(report.report_id),
        event_id=str(event_id), incident_id=str(incident_id), users=count, version=version)


app.router.lifespan_context = workers(consumer("qc.incidents", ingest), publisher("incidents"))


@app.get("/internal/v1/incidents")
def list_incidents(identity: Identity):
    with database() as db, db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("""
            SELECT i.id, i.category, i.version, i.status, i.observed_at,
                   ST_Y(i.location::geometry) AS lat, ST_X(i.location::geometry) AS lon,
                   count(DISTINCT r.user_id) AS users
            FROM incidents i JOIN incident_reports r ON r.incident_id=i.id
            GROUP BY i.id ORDER BY i.observed_at DESC,i.id LIMIT 500
        """).fetchall()


class Update(BaseModel):
    expected_version: int = Field(ge=1)
    status: Literal["open", "resolved"]


@app.patch("/internal/v1/incidents/{incident_id}")
def update(incident_id: UUID, update: Update, identity: Identity):
    if identity.role != "admin":
        raise HTTPException(403, "Se requiere el rol administrador")
    with database() as db:
        row = db.execute("""
            UPDATE incidents SET status=%s, version=version+1
            WHERE id=%s AND version=%s RETURNING version
        """, (update.status, incident_id, update.expected_version)).fetchone()
        if row:
            return {"id": incident_id, "status": update.status, "version": row[0]}
        if not db.execute("SELECT 1 FROM incidents WHERE id=%s", (incident_id,)).fetchone():
            raise HTTPException(404, "Incidencia inexistente")
        raise HTTPException(409, "La versión de la incidencia cambió")
