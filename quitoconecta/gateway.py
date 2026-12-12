import asyncio
import os
import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from .auth import Identity
from .contracts import Accepted, LimitedReportRoute, REPORT_ERRORS, Report, service

app = service("Gateway")
app.add_middleware(LimitedReportRoute)


@app.post("/v1/reports", status_code=202, responses=REPORT_ERRORS)
async def submit_report(
    report: Report,
    identity: Identity,
) -> Accepted:
    _, token = identity
    reports_url = os.getenv("QC_REPORTS_URL", "http://127.0.0.1:8001").rstrip("/")
    try:
        async with asyncio.timeout(3), httpx.AsyncClient(timeout=httpx.Timeout(3, connect=1)) as client:
            result = await client.post(
                f"{reports_url}/internal/v1/reports",
                json=report.model_dump(mode="json"),
                headers={"Authorization": f"Bearer {token}"},
            )
    except (TimeoutError, httpx.RequestError) as error:
        raise HTTPException(503, "Reports no está disponible") from error

    if result.status_code == 202:
        try:
            return Accepted.model_validate_json(result.content)
        except ValidationError as error:
            raise HTTPException(503, "Reports devolvió una respuesta inválida") from error
    if result.status_code == 409:
        raise HTTPException(409, "El report_id ya se usó con otro contenido")
    raise HTTPException(503, "Reports no pudo registrar el reporte")
