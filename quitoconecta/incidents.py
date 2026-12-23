import os
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row

from .auth import Identity
from .contracts import Report, Update, service
from .runtime import ALERT, consumer, database, database_error, enqueue, log, publisher, workers

app = service("Incidents")
app.add_exception_handler(psycopg.Error, database_error)
POINT = "ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography"
RADIUS = int(os.getenv("QC_GROUP_RADIUS_M", "100"))
WINDOW = timedelta(minutes=int(os.getenv("QC_GROUP_WINDOW_MIN", "30")))
TRANSITIONS = {
    "open": {"pending", "verifying", "confirmed", "resolved", "dismissed"},
    "pending": {"verifying", "confirmed", "resolved", "dismissed"},
    "verifying": {"pending", "confirmed", "resolved", "dismissed"},
    "confirmed": {"verifying", "resolved", "dismissed"},
    "resolved": {"open"}, "dismissed": {"open"},
}


def confidence(users, status):
    if status == "dismissed":
        return "descartada"
    if status == "confirmed" or users >= 3:
        return "alta"
    return "media" if users == 2 else "inicial"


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
            WHERE category=%s AND status NOT IN ('resolved','dismissed')
              AND observed_at BETWEEN %s AND %s
              AND ST_DWithin(location,{POINT},%s)
            ORDER BY ST_Distance(location,{POINT}),id LIMIT 1 FOR UPDATE
        """, (report.category, observed-WINDOW, observed+WINDOW, *coords, RADIUS, *coords)).fetchone()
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
        rows = cursor.execute("""
            SELECT i.id, i.category, i.version, i.status, i.observed_at,
                   ST_Y(i.location::geometry) AS lat, ST_X(i.location::geometry) AS lon,
                   count(DISTINCT r.user_id) AS users, count(*) AS reports
            FROM incidents i JOIN incident_reports r ON r.incident_id=i.id
            GROUP BY i.id ORDER BY i.observed_at DESC,i.id LIMIT 500
        """).fetchall()
    return [dict(row, confidence=confidence(row["users"], row["status"])) for row in rows]


@app.get("/internal/v1/incidents/{incident_id}/history")
def history(incident_id: UUID, identity: Identity):
    with database() as db, db.cursor(row_factory=dict_row) as cursor:
        if not cursor.execute("SELECT 1 FROM incidents WHERE id=%s", (incident_id,)).fetchone():
            raise HTTPException(404, "Incidencia inexistente")
        return cursor.execute("""
            SELECT version,previous_status,status,recorded_at FROM incident_audit
            WHERE incident_id=%s ORDER BY version DESC LIMIT 100
        """, (incident_id,)).fetchall()


@app.get("/internal/v1/moderation/summary")
def moderation_summary(identity: Identity):
    if identity.role not in ("admin", "moderator"):
        raise HTTPException(403, "Se requiere un rol de moderación")
    with database() as db, db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("""
            SELECT category, status, CASE
                WHEN ST_Y(location::geometry) > -.19 THEN 'norte'
                WHEN ST_Y(location::geometry) > -.24 THEN 'centro'
                ELSE 'sur' END AS zone, count(*) AS total
            FROM incidents GROUP BY category, status, zone
            ORDER BY zone, category, status
        """).fetchall()


@app.patch("/internal/v1/incidents/{incident_id}")
def update(incident_id: UUID, update: Update, identity: Identity):
    if identity.role not in ("admin", "moderator"):
        raise HTTPException(403, "Se requiere un rol de moderación")
    with database() as db:
        prior = db.execute("SELECT status,version FROM incidents WHERE id=%s FOR UPDATE", (incident_id,)).fetchone()
        if not prior:
            raise HTTPException(404, "Incidencia inexistente")
        if prior[1] != update.expected_version:
            raise HTTPException(409, "La versión de la incidencia cambió")
        if update.status not in TRANSITIONS[prior[0]]:
            raise HTTPException(409, "Transición de estado inválida")
        row = db.execute("""
            UPDATE incidents SET status=%s, version=version+1
            WHERE id=%s AND version=%s RETURNING version
        """, (update.status, incident_id, update.expected_version)).fetchone()
        db.execute("""
            INSERT INTO incident_audit (incident_id,version,actor,previous_status,status)
            VALUES (%s,%s,%s,%s,%s)
        """, (incident_id, row[0], identity.subject, prior[0], update.status))
        return {"id": incident_id, "status": update.status, "version": row[0]}
