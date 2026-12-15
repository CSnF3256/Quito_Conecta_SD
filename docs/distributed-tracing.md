# Trazabilidad distribuida

OpenTelemetry instrumenta el servidor FastAPI y el cliente HTTPX de Gateway. El contexto W3C se guarda en el outbox, se copia a encabezados AMQP y se recupera al consumir. Los spans manuales cubren apertura de conexiones PostgreSQL, encolado, publicación y procesamiento. Las consultas individuales y el tránsito de tramas WebSocket carecen de spans específicos.

La exportación usa OTLP HTTP a Jaeger. El muestreo de trazas raíz se ajusta con `QC_TRACE_RATIO` y respeta la decisión del contexto padre. Los spans manuales omiten JWT, cuerpo del reporte y sentencias SQL. El panel se escucha en loopback.

En Jaeger, busca el servicio `qc-gateway` después de enviar un reporte. Abre un POST reciente y localiza la llamada interna, `outbox.enqueue`, `amqp.publish` y `amqp.process`. El segundo usuario corroborante genera otra publicación y consumo en Alerts. Examina los tiempos de inicio y duración para distinguir RPC, espera asíncrona y consumo. Al detener Incidents se observará que el POST aún puede terminar con 202 y que la rama asíncrona aparecerá tras el reinicio. Para diagnosticar un fallo HTTP, consulta GET de incidencias durante la parada y busca el span marcado con error.

Referencias de implementación: [Propagación en OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/propagation/) y [Guía de Jaeger 2.11](https://www.jaegertracing.io/docs/2.11/getting-started/).
