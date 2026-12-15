# Observabilidad

Levanta los dos archivos Compose indicados en el README. Prometheus recoge `/metrics` de cada aplicación y el endpoint del plugin de RabbitMQ. Grafana aprovisiona el datasource `qc-prometheus` y el dashboard **QuitoConecta · Laboratorio** desde `infra/grafana`. El usuario es `admin` y la contraseña inicial proviene de `QC_GRAFANA_PASSWORD`.

El dashboard muestra tasa HTTP, p95 basado en histogramas, 5xx, estado de destinos de scrape, cola, eventos, memoria residente y CPU de procesos. Espera varios scrapes y ejecuta solicitudes para generar muestras. `up` indica accesibilidad del destino en el instante de scrape. El SLO se calcula sobre solicitudes y una ventana explícita, como en el laboratorio de diciembre.

Los logs estructurados siguen disponibles en Docker con correlation ID. Jaeger usa almacenamiento local en memoria y pierde el historial al reiniciar. Prometheus retiene muestras durante 24 horas.
