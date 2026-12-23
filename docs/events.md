# Contratos de eventos

| Routing key v1 | Productor | Consumidor | Campos de dominio |
|---|---|---|---|
| `qc.incident.reported.v1` | Reports | Incidents | event_id, correlation_id, report_id, user_id, category, lat, lon, description, observed_at |
| `qc.alert.requested.v1` | Incidents | Alerts | event_id, correlation_id, incident_id, category, lat, lon, users, version |

El exchange es `qc.events`. Se usa entrega al menos una vez. Antes de publicar se guarda el evento con el cambio que lo origina. El publicador usa confirmaciones y espera el enrutamiento. Cuando hay una duda después de enviar, la misma clave se puede publicar de nuevo. Incidents guarda el ID procesado en la transacción de agrupamiento y confirma la entrega después. La bandeja de alertas tiene clave única por sujeto e ID de evento. El cliente WebSocket filtra IDs repetidos dentro de su sesión.

Los mensajes inválidos van a `qc.invalid` con identificador, cola y clase de error. El encabezado AMQP `traceparent` propaga W3C, y el outbox guarda el contexto antes de la publicación. Las transiciones se auditan en SQL. ReportMerged, ConfidenceChanged y StatusUpdated quedan disponibles como nombres del diseño para futuras integraciones y carecen de consumidores externos en esta versión.
