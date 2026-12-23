# Viajes y avisos preventivos

El Gateway autentica cada operación con la sesión activa. Las rutas de la API usan el identificador del titular de la sesión. Las claves externas compuestas impiden utilizar lugares de otra cuenta. Cambiar un lugar modifica todos sus recorridos. Un lugar en uso devuelve 409 al intentar borrarlo.

```mermaid
flowchart TD
  UI[Mis viajes] --> Gateway
  Gateway -->|Lugares y horarios| DB[(PostgreSQL y PostGIS)]
  Incidents -->|Estado y ubicación| DB
  Worker[Proceso trips] -->|Consulta cada ciclo| DB
  Worker -->|Transacción| Inbox[Bandeja y cola de entregas]
  Inbox --> Alerts
  Alerts --> UI
  Inbox --> Worker
  Worker -->|Web Push| SW[Service worker]
```

## Contratos

| Ruta | Métodos | Uso |
| --- | --- | --- |
| /v1/places y /v1/trips | GET, POST | Listar y crear |
| /v1/places/{id} y /v1/trips/{id} | PUT, DELETE | Reemplazar o eliminar |
| /v1/trips/{id}/incidents | GET | Afectaciones actuales, hasta 100 |
| /v1/push/key | GET | Clave pública de aplicación |
| /v1/push/subscriptions | POST | Registrar navegador |
| /v1/push/subscriptions/{id} | DELETE | Desvincular |

Ejemplos interactivos en /docs. Los días van de lunes (1) a domingo (7). Los puntos intermedios usan lat y lon. Los segmentos unen puntos en orden y el radio se mide en metros. El filtro de usuarios distintos se considera satisfecho para incidentes confirmados por moderación.

## Operación

El proceso trips revisa hoy y mañana en America/Guayaquil. Considera desde el inicio de la anticipación hasta antes de la salida. Descarta incidentes resueltos, descartados o con más de 24 horas desde la observación. El intervalo de espera entre ciclos es de diez segundos. La clave viaje, incidente y salida evita repetir un aviso al reintentar. La bandeja se guarda antes de contactar al proveedor. Si el servicio cae, recupera las salidas aún vigentes al reiniciar. No reproduce viajes vencidos.

La migración 004 crea cinco roles SQL y rota sus claves en volúmenes separados. Cada proceso monta solo su clave en modo lectura. Reports e Incidents comparten el outbox con políticas por productor. El superusuario qc queda reservado para la base y las migraciones. Los servicios de mensajería aún comparten el usuario de RabbitMQ.

El worker reutiliza PostgreSQL y consulta una vista de incidencias en vez de depender del WebSocket abierto. Este acoplamiento limita la independencia de los servicios. No hay garantía de que una carretera paralela se distinga ni de entrega exacta al dispositivo. Se permiten hasta cinco intentos por dispositivo con espera creciente. HTTP 404 y 410 eliminan suscripciones caducadas. Los avisos externos omiten nombres, ubicaciones y horarios. El contenido detallado requiere iniciar sesión.

Las claves VAPID se generan en la primera vinculación y persisten en la base. Protege los respaldos. Configura QC_PUSH_CONTACT con una URL de contacto o mailto válido del operador. Se admiten los hosts de FCM, Mozilla y Apple indicados en trips.py. No se realiza seguimiento continuo por GPS.

## Verificación

Ejecuta las pruebas con una base de laboratorio aislada. Las pruebas crean cuentas y reportes ficticios. Para desarrollo local instala requirements-distributed.txt, pytest y playwright con Chrome disponible.

```powershell
python -m pytest tests/test_trips.py -q
$env:QC_TEST_URL = 'http://127.0.0.1:8000'
python -m pytest tests/test_live.py -q
python lab/check_trips_ui.py
```

La prueba de navegador simula un móvil sin acceso a mapas externos. Para validar Web Push de extremo a extremo usa un navegador real con notificaciones permitidas, programa un viaje, cierra la pestaña y crea un reporte cercano desde otra sesión. Revisa el aviso, la bandeja y la ausencia de repeticiones. Repite con el viaje pausado y con un incidente alejado. La entrega al sistema operativo requiere una prueba manual.
