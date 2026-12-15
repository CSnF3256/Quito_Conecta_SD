# QuitoConecta
## Laboratorio de fallos parciales y consistencia distribuida

**Universidad de Las Américas** · Facultad de Ingeniería y Ciencias Aplicadas

**Proyecto integrador de Sistemas Distribuidos** · Preparación del entregable de enero de 2027

**Docente** · Hugo Fernando Chimbo Acosta

**Fecha del ensayo** · 14 de diciembre de 2026, Quito (UTC−05:00)

**Repositorio** · [Quito_Conecta_SD](https://github.com/CSnF3256/Quito_Conecta_SD) · Etiqueta local `v0.2.0-lab`

| Integrante | Responsabilidad según el diseño |
|---|---|
| Camila Silva Figueroa | Gateway, Reports y seguridad |
| Sebastián Rubio | Incidents, datos y consistencia |
| Alfredo Chiguano | Infraestructura, mensajería y resiliencia |
| Joel Chico | Interfaz, mapa y alertas |

## 1. Matriz del plan de pruebas distribuidas

Las metas provienen de las secciones 2.2, 4.3 y 5 del diseño de Semana 12. El ensayo del 14 de diciembre se ejecutó con datos sintéticos en un único anfitrión.

| ID | Hipótesis según el diseño | Métrica o criterio | Instrumento |
|---|---|---|---|
| P1 | Tres usuarios cercanos corroboran el mismo hecho y un reporte a más de 100 m genera otra incidencia | 3 usuarios distintos, dos incidencias verificadas y 0 alertas al cliente lejano | HTTP, dos WebSockets y SQL |
| P2 | La cola conserva los reportes con Incidents detenido y el consumidor los recupera al reiniciar | 5 respuestas `202`, pérdida 0 de 5 y recuperación ≤60 s | Compose, HTTP y SQL |
| P3 | Repetir un reporte no duplica la escritura | 1 fila, respuesta `202` idéntica y `409` para otro contenido | HTTP concurrente y SQL |
| P4 | La reentrega y un segundo evento antiguo del mismo reporte no modifican la incidencia | Misma versión tras ambos eventos | AMQP, log de duplicado y SQL |
| P5 | Un mensaje inválido va a la cola de revisión | Presencia del ID y motivo | AMQP, log y conteo de cola |
| P6 | Dos cambios con la misma versión compiten por una escritura | Un `200`, un `409`, versión 3 → 4 | HTTP concurrente |
| P7 parcial | El Gateway exige un JWT válido y la operación de estado exige administrador | `401` y `403`. `429` pendiente | HTTP |
| P8 | Dos instancias de Reports comparten la clave de idempotencia | 1 fila y URL de Gateway disponible tras detener una réplica | Pendiente en Compose |
| P9 | Un certificado no autorizado se rechaza con mTLS | Fallo de conexión | Fuera de este ensayo |
| P10 piloto | La API mantiene latencia y éxito bajo carga nominal de consulta | 10 solicitudes/s, 20 clientes, 60 s. Metas de diseño para el ensayo completo de 30 min: ≥99 % válidas, p95 ≤500 ms y p99 ≤1.000 ms | Cliente asíncrono, CSV y RPC |
| NET | Un corte selectivo Reports–RabbitMQ conserva la escritura y permite publicar después | `202` durante el corte, 1 fila en outbox y 1 reporte procesado al restituir el enlace | Docker network, HTTP, SQL y logs |
| DB | Durante la caída de PostgreSQL se rechazan nuevas escrituras | `503`, 0 filas del intento fallido y `202` tras reintentar | Compose, HTTP y SQL |

## 2. Entorno de laboratorio e instrumental

Docker Engine 29.9.2, Compose 5.6.1 y motor Linux x86_64 en Docker Desktop para Windows. El motor informó 12 CPU y 7,39 GiB de memoria. PostgreSQL 16.9, PostGIS 3.5.2 y RabbitMQ 4.1.8 corrieron en contenedores separados. Los cuatro servicios usaron Python 3.12, FastAPI 0.168.1 y Uvicorn 0.57.0. El generador de carga corrió en Windows y accedió al Gateway por loopback en el puerto 18080.

```text
Navegador / cliente ── HTTP y WS ── Gateway
                                      ├── HTTP ── Reports
                                      ├── HTTP ── Incidents
                                      └── WS   ── Alerts

Reports ──── red data ── PostgreSQL/PostGIS ── red data ── Incidents
Reports ── red messages ── RabbitMQ ── red messages ── Incidents / Alerts
```

- **Métricas.** El cliente registra fecha UTC, operación, fase, código HTTP y duración monotónica en `http.csv`. El Gateway registra la latencia de sus saltos internos como `duration_ms` en eventos `rpc`. SQL verifica filas, versiones y outbox. RabbitMQ aporta profundidad de la cola de revisión.
- **Agregación.** Docker usa el driver `local` con rotación. El guion exporta `docker compose logs --timestamps --since <inicio>` para los seis contenedores. El artefacto conserva prefijos de servicio, timestamps y eventos estructurados.
- **Trazabilidad.** El Gateway genera `X-Correlation-ID`, Reports lo guarda en el evento y lo propaga por AMQP. Incidents y Alerts conservan el mismo ID al procesar y al publicar una alerta. Se reconstruye el recorrido por correlación de logs, sin un recolector de spans.

## 3. Ejecución y evidencia cuantitativa

Arrancar un proyecto de laboratorio nuevo, verificar su estado con `docker compose ps` y ejecutar el [guion de laboratorio](run.py) con el puerto asignado. Los [comandos de reproducción](../README.md#pruebas-distribuidas) incluyen la generación de gráficas. El ensayo registrado usó el proyecto `qc-enero-lab`, puerto 18080 y 60 s de carga nominal.

1. **P1, P6 y P3.** Se abrieron dos WebSockets, uno cerca del reporte y otro en el sur de Quito. Se enviaron tres reportes cercanos con identidades distintas y un cuarto fuera del radio de agrupación. Se verificó la incidencia corroborada y el identificador separado del reporte lejano. El cliente cercano recibió alertas con la segunda y la tercera corroboración. Luego se enviaron dos cambios simultáneos con versión 3 y se repitió el primer reporte con cuatro reenvíos concurrentes y una variante de contenido.
2. **P2.** Se detuvo Incidents. Se enviaron cinco reportes y se consultó la vista durante la caída. La escritura respondió `202` cinco veces y la consulta devolvió `503`. Tras iniciar Incidents, se exigió comprobar los cinco identificadores en SQL. El RTO se midió desde que Compose confirmó el servicio detenido hasta que el guion observó todos los identificadores.
3. **NET.** Se desconectó solamente Reports de `qc-enero-lab_messages`. El Gateway y la conexión de Reports con PostgreSQL siguieron activos. El reporte devolvió `202`, el outbox contenía una fila y todavía no existía la asociación en Incidents. Al reconectar Reports, la asociación se observó en SQL. El tiempo incluye el periodo de aislamiento del ensayo y las consultas de verificación.
4. **P4 y P5.** Se reinyectó el evento del escenario NET con el ID original. Luego se inyectó un ID nuevo con la misma clave de reporte y una marca temporal anterior. Se comprobó que se consumió el segundo evento y que la versión siguió en 1. Un mensaje carente de campos del dominio llegó a `qc.invalid`.
5. **DB.** Se detuvo PostgreSQL y se exigió `503` al registrar. Después de iniciar la base se verificó la ausencia de la solicitud fallida, se reenvió el mismo identificador y se comprobó `202` y la asociación materializada.
6. **P10 piloto.** Después de restaurar las dependencias, 20 clientes lógicos realizaron consultas `GET /v1/incidents` con inicios escalonados cada 100 ms. Se calculó el percentil de rango más próximo para respuestas válidas con las muestras individuales. El patrón mide consulta bajo carga de lectura.

| Caso | Resultado observado | Evaluación |
|---|---|---|
| P1 | Tres usuarios en una incidencia, cuarto reporte separado y cero alertas al cliente distante durante la observación | Cumple el escenario funcional |
| P2 | 5 aceptados, 5 recuperados, 0 perdidos; RTO 5,14 s | Dentro de 60 s |
| P3 | Una fila después de cuatro reenvíos, mismo `202` y `409` para otro contenido | Cumple |
| P4 | Versión 1 antes y después | Cumple para el reporte repetido |
| P5 | Mensaje inválido enviado a `qc.invalid` | Cumple el caso de esquema inválido |
| P6 | `200` y `409`; versión final 4 | Cumple |
| P7 parcial | `401` y `403` | Límite de tasa pendiente |
| NET | `202`, una fila en outbox durante el corte y un reporte recuperado; 2,093 s | Recuperación observada |
| DB | `503`, cero filas del intento fallido y `202` después del reinicio | Cumple política de escritura |

### Resultados de latencia

| Indicador | Muestra | Resultado | Meta del diseño |
|---|---:|---:|---:|
| GET de incidencias durante el piloto | 600 | 600 válidas de 600, p95 126,136 ms, p99 150,426 ms | ≥99 % válidas durante 30 min, p95 ≤500 ms y p99 ≤1.000 ms |
| RPC interno de consulta registrado durante el piloto | 595 | p95 101,107 ms, p99 125,807 ms | p95 ≤150 ms y p99 ≤400 ms |
| POST aceptados durante los escenarios funcionales y de fallo | 16 | p95 181,528 ms, p99 181,528 ms | Umbrales API de 500 y 1.000 ms |
| Consulta con Incidents detenido | 1 | 972,398 ms hasta `503` | Presupuesto interno de 3 s |
| POST con PostgreSQL detenido | 1 | 2.974,805 ms hasta `503` | Presupuesto interno de 3 s |
| Alerta al cliente cercano desde el inicio del POST | 2 | 547,0 y 593,0 ms | p95 ≤2 s y p99 ≤5 s |
| RTO al detener Incidents | 1 | 5,14 s | ≤60 s |
| Pérdida de reportes aceptados en P2 | 5 | 0 | 0 |

Los dos tiempos de alerta incluyen el viaje del POST hasta la aceptación HTTP. Se informan como observaciones individuales. El CSV contiene 600 consultas exitosas y el archivo de logs contiene 595 registros RPC exitosos en la ventana de carga. Los percentiles RPC se calculan sobre esos 595 registros disponibles. El 100 % observado corresponde a 60 segundos. La disponibilidad de 30 minutos queda pendiente.

![Latencia HTTP con marcas de fallos inducidos](evidence/pilot-2026-12-14/fallos.png)

![Latencia de las consultas durante el piloto](evidence/pilot-2026-12-14/carga.png)

### Traza de la recuperación de NET

Extracto de los campos registrados para `correlation_id=e3e49943-9ce0-4b50-a373-c66402702c73` y `event_id=959145ac-ec03-4ad7-8a4e-0e866c8980d9`. El evento `NET-fallo` marca la desconexión a las 00:07:54.972 UTC según el reloj del guion, mientras que el log de contenedor usa el reloj del motor Linux. El orden dentro de un mismo registro y las consultas SQL determinan la secuencia observada. Los dos relojes presentaron desfase.

```text
00:07:54.695 UTC  reports    accepted
00:07:54.699 UTC  gateway    rpc /internal/v1/reports status=202 duration_ms=44.770
00:07:56.240 UTC  reports    published qc.incident.reported.v1
00:07:56.434 UTC  incidents  merged users=1 version=1
00:08:00.939 UTC  incidents  duplicate
```

Los logs completos, marcadores del guion y solicitudes individuales están en [compose.log](evidence/pilot-2026-12-14/compose.log), [cases.json](evidence/pilot-2026-12-14/cases.json) y [http.csv](evidence/pilot-2026-12-14/http.csv).

## 4. Discusión de desviaciones y correcciones

- **Escrituras durante la partición.** La prueba NET aisló un enlace local, con PostgreSQL accesible por otra red. El outbox hizo posible aceptar el reporte y diferir la publicación. Bajo confirmación AMQP incierta, la publicación puede repetirse, por lo que la operación de Incidents une la deduplicación y el cambio de estado en una sola transacción. El ACK se emite después del commit. El corte duró poco y no caracteriza pérdida intermitente, latencia asimétrica ni caída del anfitrión. [Guía de fiabilidad de RabbitMQ](https://www.rabbitmq.com/docs/reliability)
- **Punto único de fallo en datos.** La caída de PostgreSQL rechazó escrituras. Esto protege el contrato de persistencia y deja indisponible el ingreso durante el fallo. Hay un único anfitrión, un broker, una base y una instancia activa de cada servicio. El ensayo aporta evidencia de recuperación y consistencia en esa topología, con alta disponibilidad por quorum pendiente de la arquitectura objetivo.
- **Coste bajo carga.** La prueba corta usa una vista de pocos registros y tráfico de consulta. Para evaluar el crecimiento deben instrumentarse memoria, conexiones activas, profundidad de cola y esperas de bloqueo. El trabajador realiza polling del outbox y abre una conexión SQL por operación. Ambas decisiones mantienen sencillo el laboratorio y pueden aumentar el coste a mayor carga. El experimento no atribuye ese coste a un recurso específico.
- **Concurrencia.** El agrupamiento usa `ST_DWithin` en metros sobre `geography`, un índice GiST y bloqueo transaccional por categoría. El cambio de estado usa una condición atómica por versión dentro de SQL. La corroboración se cuenta desde los usuarios distintos asociados al incidente. [PostGIS ST_DWithin](https://postgis.net/docs/ST_DWithin.html) · [Bloqueos explícitos de PostgreSQL](https://www.postgresql.org/docs/16/explicit-locking.html)
- **Desviaciones funcionales.** La interfaz usa JavaScript nativo y Leaflet. Los servicios comparten un rol de laboratorio en la base. El consumo AMQP usa una entrega a la vez con `basic_get`. Quedan pendientes reloj de Lamport persistente, límites de tasa y colas, presupuesto de reintentos con jitter, separación de roles SQL, prueba de escalado y mTLS opcional. El caso P4 cubre la reentrega y un ID de evento nuevo del mismo reporte, además queda pendiente la reconciliación general de vistas con actualizaciones fuera de orden.

## 5. Bitácora de validación crítica de IA generativa

| Registro real | Comprobación | Decisión |
|---|---|---|
| Solicitud del 14 de diciembre, extracto literal: «puedes construir el sistema de acuerdo al diseño que te envie anteriormente para que podamos avanzar con el siguiente entregable» | Se retomaron los criterios P1–P10 y los límites de las secciones 2 y 4 del diseño | Se conservaron los cuatro servicios y se separó el alcance probado del previsto |
| Consigna del usuario, extracto literal: «Demostrar empírica y cuantitativamente que su sistema distribuido tolera fallos parciales, mitiga particiones de red y mantiene la consistencia» | Se contrastó la confirmación del publicador y el ACK con la documentación de RabbitMQ, y la inyección de partición con el comando documentado de Docker | Se probaron la interrupción del consumidor y la pérdida del enlace del publicador como fallos independientes. Se registraron eventos y SQL además del código HTTP |
| Revisión de la interpretación de rendimiento por Codex | Se distinguió latencia del cliente, salto RPC y tiempo de materialización. Se comprobó el tamaño de muestra en el CSV | No se extrapoló el piloto de 60 s al SLO de 30 min ni se calcularon percentiles de alerta con dos muestras |

No se registró una librería inventada en esta ejecución. La disponibilidad de Docker y las dependencias se verificó ejecutando sus comandos. El informe y las calificaciones quedan sujetos a revisión por el equipo docente y los integrantes. El criterio de verificación humana sigue el enfoque de UNESCO para uso de IA en educación.

## 6. Conclusiones técnicas

La versión de laboratorio cubre ingreso durable, procesamiento posterior por RabbitMQ, corroboración en PostGIS, notificación de proximidad y escritura optimista. Durante la caída de Incidents y la partición del publicador se recuperaron todos los reportes aceptados de esos casos. Durante la caída de la base, el servicio rechazó la escritura y admitió el reintento una vez restaurada. Antes de la entrega formal quedan por ejecutar el ensayo sostenido de P10 y los escenarios pendientes de la matriz, revisar la evidencia con el equipo y completar la coevaluación.

## 7. Referencias (APA)

- Docker, Inc. (s. f.). *docker network disconnect*. Docker Docs. https://docs.docker.com/reference/cli/docker/network/disconnect/
- PostgreSQL Global Development Group. (s. f.). *Explicit locking (PostgreSQL 16)*. https://www.postgresql.org/docs/16/explicit-locking.html
- PostGIS Project. (s. f.). *ST_DWithin*. https://postgis.net/docs/ST_DWithin.html
- RabbitMQ Team. (s. f.). *Reliability guide*. https://www.rabbitmq.com/docs/reliability
- Silva Figueroa, C., Rubio, S., Chiguano, A., & Chico, J. (2026). *QuitoConecta: Plataforma distribuida para integrar, corroborar y notificar incidencias viales en Quito* [Memoria de diseño]. Universidad de Las Américas.
- UNESCO. (2023). *Guidance for generative AI in education and research*. https://unesdoc.unesco.org/ark:/48223/pf0000386693

## Anexo A. Matriz de coevaluación

Cada evaluador completa la autoevaluación y las tres evaluaciones entre pares con una nota de 1 a 10. Considerar participación en montaje, ejecución, verificación de evidencias y comunicación de hallazgos. El espacio de evidencia admite enlaces al registro de laboratorio o al historial de trabajo del equipo.

| Evaluador | Camila | Sebastián | Alfredo | Joel | Evidencia de participación |
|---|---:|---:|---:|---:|---|
| Camila | Pendiente (auto) | Pendiente | Pendiente | Pendiente | Pendiente |
| Sebastián | Pendiente | Pendiente (auto) | Pendiente | Pendiente | Pendiente |
| Alfredo | Pendiente | Pendiente | Pendiente (auto) | Pendiente | Pendiente |
| Joel | Pendiente | Pendiente | Pendiente | Pendiente (auto) | Pendiente |
