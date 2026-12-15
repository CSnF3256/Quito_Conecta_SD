from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Header, HTTPException
from psycopg.types.json import Jsonb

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
            INSERT INTO reports VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING report_id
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
