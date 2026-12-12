# QuitoConecta · avance inicial

QuitoConecta propone reunir reportes de incidencias viales en Quito, agrupar observaciones del mismo hecho y avisar a las personas cercanas. Este avance de la primera entrega implementa el ingreso de reportes en dos servicios FastAPI independientes.

```text
Cliente ── POST /v1/reports (JWT) ──> Gateway ── HTTP ──> Reports ──> SQLite
```

- Gateway valida el JWT, los campos del reporte y el límite de 16 KiB. Devuelve un error controlado si Reports deja de responder.
- Reports registra el reporte con estado `pending`. La clave `(user_id, report_id)` impide duplicar el registro. Repetir la misma solicitud devuelve el mismo `202`. Cambiar el contenido con la misma clave devuelve `409`.
- Swagger UI y OpenAPI están disponibles en `/docs` y `/openapi.json` del Gateway. El endpoint `/health` comprueba que el proceso responde.

## Ejecutar con Docker Compose

En PowerShell, desde la raíz del repositorio y con Docker Desktop iniciado:

```powershell
$env:QC_JWT_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
docker compose up -d --build
docker compose exec gateway python -m quitoconecta.token ciudadana-demo
```

Abre http://localhost:8000/docs, pulsa **Authorize** y pega el JWT generado. La clave y las identidades son para una demostración local. El puerto de Reports queda dentro de la red de Compose.

## Ejecutar con Python

Con Python 3.12, instala las dependencias en un entorno virtual.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:QC_JWT_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
Start-Process .\.venv\Scripts\python.exe -ArgumentList '-m uvicorn quitoconecta.reports:app --port 8001'
Start-Process .\.venv\Scripts\python.exe -ArgumentList '-m uvicorn quitoconecta.gateway:app --port 8000'
.\.venv\Scripts\python.exe -m quitoconecta.token ciudadana-demo
```

## Demostración

En Swagger UI ejecuta `POST /v1/reports` con este reporte ficticio. Para iniciar una demostración nueva, genera otro UUIDv4, por ejemplo con `[guid]::NewGuid()` en PowerShell.

```json
{
  "report_id": "bc5f08a8-d117-49d8-8e97-d815f0e631f6",
  "category": "arbol_caido",
  "lat": -0.1873,
  "lon": -78.4872,
  "description": "Árbol caído en un carril de la avenida Amazonas"
}
```

1. Envía el reporte autenticado. Debe devolver `202` con el mismo `report_id` y estado `pending`.
2. Reenvía el mismo JSON. La respuesta debe coincidir.
3. Cambia la descripción conservando el identificador. Debe devolver `409`.
4. Retira la autorización y prueba de nuevo. Debe devolver `401`.

## Verificación del avance

En dos procesos locales se comprobó la generación de OpenAPI, JWT ausente o inválido (`401`), coordenadas inválidas (`422`), límite del cuerpo (`413`), cuatro envíos concurrentes con una sola fila (`202`), conflicto de contenido (`409`), servicio detenido (`503`) y persistencia tras reiniciar Reports. Se validó la configuración de Compose con `docker compose config --quiet`. La ejecución en contenedores queda por verificar.

## Alcance frente al diseño

Se usa SQLite como almacenamiento temporal de la demo. Quedan pendientes PostgreSQL/PostGIS, el outbox y RabbitMQ, el consumidor Incidents, la agrupación, el mapa y Alerts con WebSocket. El hito H1 del informe requiere que Incidents consuma un mensaje desde RabbitMQ. El flujo disponible llega hasta el registro durable en Reports.
