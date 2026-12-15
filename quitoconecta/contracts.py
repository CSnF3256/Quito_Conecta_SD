from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, UUID4
from .telemetry import install


class Update(BaseModel):
    expected_version: int = Field(ge=1)
    status: Literal["open", "resolved", "pending", "verifying", "confirmed", "dismissed"]


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: UUID4
    category: Literal["accidente", "cierre_vial", "arbol_caido"]
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Accepted(BaseModel):
    report_id: UUID4
    status: Literal["pending"] = "pending"


class Error(BaseModel):
    detail: str


REPORT_ERRORS = {
    401: {"model": Error, "description": "Token ausente o inválido"},
    409: {"model": Error, "description": "Identificador reutilizado con otro contenido"},
    413: {"model": Error, "description": "Cuerpo superior a 16 KiB"},
    422: {"model": Error, "description": "Reporte inválido"},
    503: {"model": Error, "description": "Servicio no disponible"},
}


def service(name: str) -> FastAPI:
    app = FastAPI(title=f"QuitoConecta · {name}", version="0.1.0")
    install(app, name)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"service": name, "status": "ok"}

    @app.exception_handler(RequestValidationError)
    async def invalid_report(request: Request, error: RequestValidationError) -> JSONResponse:
        fields = ", ".join(dict.fromkeys(".".join(map(str, issue["loc"])) for issue in error.errors()))
        return JSONResponse(status_code=422, content={"detail": f"Campos inválidos: {fields}"})

    return app


class LimitedReportRoute:
    """Limit a report body before FastAPI buffers and parses it."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"} or not scope["path"].startswith(("/v1/", "/internal/v1/")):
            await self.app(scope, receive, send)
            return

        size = 0

        async def limited_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > 16 * 1024:
                raise HTTPException(413, "El cuerpo supera 16 KiB")
            return message

        await self.app(scope, limited_receive, send)
