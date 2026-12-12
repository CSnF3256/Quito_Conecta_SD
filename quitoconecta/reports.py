import os
import sqlite3
from contextlib import asynccontextmanager, closing
from fastapi import HTTPException

from .auth import Identity
from .contracts import Accepted, LimitedReportRoute, REPORT_ERRORS, Report, service


def connect() -> sqlite3.Connection:
    return sqlite3.connect(os.getenv("QC_REPORTS_DB", "reports.sqlite3"), timeout=2)


@asynccontextmanager
async def lifespan(app):
    with closing(connect()) as database, database:
        database.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                user_id TEXT NOT NULL,
                report_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (user_id, report_id)
            )
        """)
    yield


app = service("Reports")
app.router.lifespan_context = lifespan
app.add_middleware(LimitedReportRoute)


@app.post("/internal/v1/reports", status_code=202, responses=REPORT_ERRORS)
def save_report(report: Report, identity: Identity) -> Accepted:
    subject, _ = identity
    key = (subject, str(report.report_id))
    payload = report.model_dump_json()
    try:
        with closing(connect()) as database, database:
            database.execute(
                "INSERT INTO reports VALUES (?, ?, ?) ON CONFLICT (user_id, report_id) DO NOTHING",
                (*key, payload),
            )
            (stored_payload,) = database.execute(
                "SELECT payload FROM reports WHERE user_id = ? AND report_id = ?", key
            ).fetchone()
            if stored_payload != payload:
                raise HTTPException(409, "El report_id ya se usó con otro contenido")
    except sqlite3.Error as error:
        raise HTTPException(503, "No se pudo guardar el reporte") from error
    return Accepted(report_id=report.report_id)
