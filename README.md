# QuitoConecta

Prototipo distribuido para registrar, corroborar y visualizar reportes viales sintéticos de Quito. El [informe técnico del laboratorio](lab/INFORME.md) describe la topología, las pruebas, los resultados medidos y sus límites.

## Arranque local

Requiere Docker Desktop en modo de contenedores Linux con Compose. En PowerShell, abre una terminal en la raíz:

```powershell
$env:QC_JWT_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:QC_DB_PASSWORD = [guid]::NewGuid().ToString('N')
$env:QC_AMQP_PASSWORD = [guid]::NewGuid().ToString('N')
$env:QC_PORT = '8000'
docker compose -f compose.distributed.yaml up -d --build --wait
docker compose -f compose.distributed.yaml exec -T gateway python -m quitoconecta.token ciudadana-demo
```

Abre [la aplicación](http://127.0.0.1:8000/) y pega el JWT en el formulario. Puedes pulsar sobre el mapa para seleccionar coordenadas. Usa tres JWT con sujetos distintos para comprobar la corroboración. El mapa base de OpenStreetMap requiere acceso a Internet. Abre [Swagger UI](http://127.0.0.1:8000/docs) para interactuar con la API.

Los secretos y el emisor de JWT pertenecen al entorno local de demostración. Mantén las mismas contraseñas cuando reutilices los volúmenes del proyecto. Reports, Incidents, Alerts, PostgreSQL y RabbitMQ se comunican en las redes internas de Compose. El Gateway expone HTTP y WebSocket en loopback.

## Pruebas distribuidas

Usa un proyecto Compose nuevo para cada ensayo. El script detiene Incidents y PostgreSQL y desconecta Reports de la red AMQP del proyecto indicado. Restaura estos componentes al terminar cada escenario. No lo ejecutes sobre un entorno con datos de usuarios.

```powershell
$env:QC_PORT = '18080'
$project = 'qc-ensayo-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
docker compose -f compose.distributed.yaml -p $project up -d --build --wait
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "httpx>=0.28,<1" "websockets>=14,<17" "matplotlib>=3.9,<4"
.\.venv\Scripts\python.exe lab/run.py --project $project --port 18080 --seconds 60 --output "lab/evidence/$project"
.\.venv\Scripts\python.exe lab/plot.py "lab/evidence/$project"
docker compose -f compose.distributed.yaml -p $project down
```

Usa `--seconds 1800` para una prueba de 30 minutos. Esta carga mide consultas REST y se ejecuta después de restaurar los componentes. `--seconds 0` ejecuta solamente los casos funcionales y de fallos. El script deja los resultados en `cases.json`, las muestras HTTP en `http.csv` y los logs agregados en `compose.log`. Las gráficas son `fallos.png` y `carga.png`.

## Contratos y entrega

| Operación | Contrato |
|---|---|
| `POST /v1/reports` | JWT. Devuelve `202` después del commit del reporte y su outbox. |
| `GET /v1/incidents` | JWT. Vista derivada con ubicación, estado, conteo de usuarios y versión. |
| `PATCH /v1/incidents/{id}` | JWT administrador. Actualiza con `expected_version` o devuelve `409`. |
| `WS /v1/stream` | Primer mensaje JSON con `token`, `lat` y `lon`. Alertas de mejor esfuerzo para clientes conectados dentro de 1 km. |

Reports almacena el reporte y su evento dentro de una transacción. El publicador usa confirmaciones AMQP y borra el evento pendiente después de confirmación. Incidents confirma la entrega después de guardar sus cambios en PostgreSQL. Combina observaciones de la misma categoría dentro de 100 m y 30 minutos, e incrementa la corroboración por usuarios distintos. La etiqueta de preparación para enero es `v0.2.0-lab`.
