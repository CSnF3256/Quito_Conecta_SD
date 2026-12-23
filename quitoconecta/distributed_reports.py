from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Header, HTTPException
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row

from .auth import Identity
from .contracts import Accepted, LimitedReportRoute, REPORT_ERRORS, Report, service
from .runtime import REPORTED, database, database_error, enqueue, log, publisher, workers

app = service("Reports")
app.router.lifespan_context = workers(publisher("reports"))
app.add_middleware(LimitedReportRoute)
app.add_exception_handler(psycopg.Error, database_error)


@app.post("/internal/v1/reports", status_code=202, responses=REPORT_ERRORS)
def save(report: Report, identity: Identity, x_correlation_id: Annotated[UUID, Header()]) -> Accepted:
    subject = identity.subject
    payload = report.model_dump(mode="json")
    with database() as db:
        inserted = db.execute("""
            INSERT INTO reports (user_id,report_id,payload,accepted_at)
            VALUES (%s,%s,%s,clock_timestamp()) ON CONFLICT DO NOTHING RETURNING report_id
        """, (subject, report.report_id, Jsonb(payload))).fetchone()
        if inserted:
            event_id = enqueue(db, "reports", REPORTED, dict(
                payload, user_id=subject, correlation_id=str(x_correlation_id),
                observed_at=datetime.now(timezone.utc).isoformat(),
            ))
        else:
            stored, = db.execute("SELECT payload FROM reports WHERE user_id=%s AND report_id=%s",
                                 (subject, report.report_id)).fetchone()
            if payload != stored:
                raise HTTPException(409, "El report_id ya se usó con otro contenido")
            return Accepted(report_id=report.report_id)
    log("accepted", correlation_id=str(x_correlation_id), event_id=event_id, report_id=str(report.report_id))
    return Accepted(report_id=report.report_id)


@app.get("/internal/v1/reports")
def own_reports(identity: Identity):
    with database() as db, db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("""
            SELECT r.report_id,r.payload,r.accepted_at,
              NOT EXISTS (SELECT 1 FROM outbox o WHERE o.producer='reports'
                  AND o.payload->>'report_id'=r.report_id::text
                  AND o.payload->>'user_id'=r.user_id) AS published
            FROM reports r WHERE user_id=%s
            ORDER BY accepted_at DESC NULLS LAST, report_id LIMIT 100
        """, (identity.subject,)).fetchall()
