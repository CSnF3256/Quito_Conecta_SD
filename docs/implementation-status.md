# Estado y plan de QuitoConecta

La rama feature/quitoconecta-complete parte de entrega-enero (35b476a). La rama main conserva el primer avance SQLite. La base distribuida ya tenía PostgreSQL/PostGIS, RabbitMQ, outbox, idempotencia de reportes, consolidación por proximidad, WebSocket, un mapa Leaflet y el guion experimental.

Antes de los cambios se ejecutó lab/run.py en un proyecto Docker aislado con carga desactivada. Pasaron agrupación y alertas, idempotencia, actualización concurrente, recuperación del consumidor, partición AMQP, reentrega, DLQ y caída de PostgreSQL. Se recuperaron 5 de 5 reportes en 4,421 s. El corte AMQP se recuperó en 1,969 s. No se repitió el piloto sostenido de la entrega anterior en esa línea base.

La revisión detectó JWT de demostración como único acceso, confianza expresada solo como conteo, ausencia de perfiles y auditoría, dependencia de logs para reconstruir solicitudes, falta de métricas continuas y permisos compartidos de SQL.

| Fase | Trabajo |
|---|---|
| 1 | Inventario, rama aislada y línea base experimental |
| 2–3 | Mantener PostgreSQL/AMQP/outbox y extender el modelo de lectura y confianza |
| 4–5 | Sesiones, roles, operaciones ciudadanas y actualización de la interfaz existente |
| 6 | OpenTelemetry, Jaeger, métricas y dashboard reproducible |
| 7–8 | Pruebas, CI, documentación, demostración y límites |

## Verificación de la ampliación

En el proyecto local qc-full se levantó el sistema con la migración aditiva, Jaeger, Prometheus y Grafana. El panel aprovisionado devolvió ocho gráficos, y Prometheus devolvió `up=1` para los cuatro servicios y RabbitMQ. Se observó la aplicación y el mapa de Quito en el navegador con una ventana estrecha.

El ensayo de regresión con observabilidad activa dio estos resultados:

| Caso | Resultado |
|---|---|
| Agrupamiento y alerta | 3 usuarios, 2 alertas cerca del punto y 0 en el cliente lejano durante la observación |
| Consumidor detenido | 5 de 5 recuperados, 0 perdidos, RTO 6,703 s |
| Aislamiento de Reports de RabbitMQ | 1 evento persistido en outbox y recuperado en 2,063 s |
| Reenvío de reportes | 1 fila, 4 reenvíos concurrentes y 409 para contenido distinto |
| Reentrega AMQP | Versión sin cambios |
| Mensaje inválido | Presente en qc.invalid |
| Cambios simultáneos | 200 y 409, versión final 4 |
| Base detenida | 503, 0 filas escritas durante el fallo y 202 al reintentar |

La integración con Jaeger comprueba el mismo trace ID en Gateway, Reports e Incidents, incluido el span de consumo. La prueba considera el retraso de exportación por lotes. También se verificó que la bandeja persistente entrega alertas sin WebSocket, aísla cuentas y admite marcar la alerta como leída.

## Pendientes y límites

- Completar la separación de credenciales y permisos de base por servicio y, si se requieren los datos del prototipo inicial, preparar y verificar la importación SQLite.
- Paginación del lado servidor, vista de detalle del reporte por ID, refinamiento de la UI de moderación y administración de roles. El operador local asigna los roles hoy. Los totales por zona usan franjas de latitud aproximadas, sin polígonos oficiales.
- Fotografías opcionales y publicación de eventos de estados o confianza para integraciones externas.
- Ajuste de backoff con jitter, validación de recuperación al escalar réplicas, mTLS y revocación inmediata de WebSockets ya abiertos.
- Una corrida de 30 minutos, escenarios bajo demora controlada, pruebas automáticas visuales de navegación y métricas comparativas de recursos.
- Infraestructura local con instancias únicas. La ejecución documentada no demuestra alta disponibilidad ni despliegue de producción.
