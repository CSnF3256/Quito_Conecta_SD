# QuitoConecta

Prototipo académico distribuido para registrar, corroborar y visualizar reportes viales sintéticos de Quito. El [informe técnico del laboratorio](lab/INFORME.md) conserva la evidencia de diciembre. La [guía de demostración](docs/demo-guide.md) cubre la ampliación con cuentas, auditoría, alertas guardadas y telemetría.

## Viajes preventivos

Si ya usas la aplicación, conserva el mismo proyecto Compose y las contraseñas de tu archivo `.env`. Vuelve a ejecutar el arranque con `--build` para desplegar la nueva imagen y la migración 003. El lanzador de Joel usa el proyecto `qc-joel-56408df`. No hace falta eliminar volúmenes.

1. Crea una cuenta ficticia e ingresa a **Mis viajes**. Guarda dos lugares mediante clics en el mapa o coordenadas.
2. Selecciona origen y destino. Elige **Añadir punto al recorrido** y pulsa en cada giro de la ruta. Los segmentos son rectos. Para guardar la vuelta, edita la ida, invierte el recorrido y cambia la hora.
3. Configura los días, hora de Quito, anticipación, radio y categorías. Activa el viaje y guarda. **Ver ruta e incidentes** muestra afectaciones actuales incluso fuera del horario.
4. Para probarlo, configura la salida para dentro de diez minutos, el día de esa salida y quince minutos de anticipación. Reporta un accidente sobre la línea desde otra cuenta. Con el mínimo de un usuario, revisa la bandeja en el siguiente minuto.
5. Para avisos con la pestaña cerrada, vincula un navegador personal y activa la opción de envío del viaje. Desvincúlalo antes de compartir el equipo. Cerrar sesión conserva la suscripción. Web Push requiere permiso, contexto seguro (HTTPS o loopback), conexión a Internet y compatibilidad del navegador.

Consulta [arquitectura, pruebas y límites](docs/viajes.md).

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

Abre [la aplicación](http://127.0.0.1:8000/) y crea una cuenta ficticia. El JWT de la CLI se admite en **Acceso de laboratorio** y es opcional. Puedes pulsar sobre el mapa para seleccionar coordenadas. Usa tres cuentas distintas para comprobar la corroboración. El mapa base de OpenStreetMap y la distribución de Leaflet requieren acceso a Internet. Abre [Swagger UI](http://127.0.0.1:8000/docs) para interactuar con la API.

## Arranque con observabilidad

Asigna una contraseña local aleatoria para Grafana y suma el segundo archivo Compose al comando de arranque. Puedes copiar `.env.example` a `.env` y rellenar los valores alfanuméricos, o exportarlos en PowerShell.

```powershell
$env:QC_GRAFANA_PASSWORD = [guid]::NewGuid().ToString('N')
docker compose -f compose.distributed.yaml -f compose.observability.yaml up -d --build --wait
```

| Interfaz | Puerto local |
|---|---|
| Gateway, SPA y WebSocket | 8000 |
| Jaeger | 16686 |
| Grafana | 3000 |
| Prometheus | Solo red Docker |

Si alguno de los puertos locales ya está ocupado, configura `QC_PORT`, `QC_JAEGER_PORT` o `QC_GRAFANA_PORT` antes de arrancar. [Observabilidad](docs/observability.md) · [Trazas distribuidas](docs/distributed-tracing.md)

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

La ampliación está documentada en [Arquitectura](docs/architecture.md), [Eventos](docs/events.md), [Seguridad](docs/security.md), [Pruebas](docs/testing.md), [Sostenibilidad](docs/sustainability.md) y [Estado de implementación](docs/implementation-status.md). El entorno conserva volúmenes existentes. La migración 002 agrega las cuentas, auditoría y notificaciones sin borrar reportes previos.
