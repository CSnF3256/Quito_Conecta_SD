# Arquitectura y datos

```mermaid
flowchart LR
    U[Navegador] -->|HTTP y WebSocket| G[Gateway y cuentas]
    G -->|HTTP interno| R[Reports]
    G -->|HTTP interno| I[Incidents y confianza]
    G -->|HTTP y WebSocket| A[Alerts]
    R --> P[(PostgreSQL / PostGIS)]
    I --> P
    A --> P
    G -->|Sesiones y perfiles| P
    R -->|Outbox y AMQP| Q[RabbitMQ]
    Q --> I
    I -->|Outbox y AMQP| Q
    Q --> A
```

| Proceso | Responsabilidad y datos |
|---|---|
| Gateway | Entrada para API y navegador, sesiones, usuarios en esquema accounts, limitación de tráfico y aislamiento de servicios internos |
| Reports | Validación, historial privado, escritura idempotente por sujeto e ID, evento pendiente en outbox |
| Incidents | Asociaciones, geografía, estados, cálculo de confianza y auditoría transaccional de transiciones |
| Alerts | Preferencias explícitas por usuario, entrega a clientes conectados y bandeja persistente para preferencias guardadas |
| PostgreSQL/PostGIS | Instancia local compartida, transacciones y geometría. Las credenciales SQL compartidas del laboratorio aún requieren separación por servicio |
| RabbitMQ | Intercambio topic, colas durables, enrutamiento, confirmaciones y reentregas |

```mermaid
sequenceDiagram
    actor Ciudadano
    participant Gateway
    participant Reports
    participant PostgreSQL
    participant RabbitMQ
    participant Incidents
    participant Alerts
    Ciudadano->>Gateway: POST /v1/reports
    Gateway->>Reports: JWT y contexto W3C
    Reports->>PostgreSQL: Commit del reporte y outbox
    Reports-->>Ciudadano: 202 por Gateway
    Reports->>RabbitMQ: Publicación confirmada
    RabbitMQ->>Incidents: IncidentReported
    Incidents->>PostgreSQL: Commit de deduplicación y asociación
    Incidents-->>RabbitMQ: ACK
    Incidents->>RabbitMQ: AlertRequested al alcanzar umbral de corroboración
    RabbitMQ->>Alerts: Evento de alerta
    Alerts->>PostgreSQL: Bandeja idempotente para preferencias autorizadas
    Alerts-->>Ciudadano: WebSocket por Gateway si coincide el punto y la categoría
```

## Confianza y estados

El agrupamiento requiere categoría igual, distancia dentro del radio y hora dentro de la ventana configurada. Los defaults siguen siendo 100 m y 30 min. Dentro de cada incidente, un usuario cuenta una vez. Un usuario indica confianza inicial, dos indican media y tres o más indican alta. Una confirmación moderada también indica alta. El descarte prevalece sobre el nivel heurístico. Estos niveles describen corroboración y moderación y carecen de interpretación probabilística.

Un incidente nuevo usa `open` por compatibilidad. Un moderador o administrador puede moverlo a pendiente, verificación, confirmación, resolución o descarte. Los estados finales permiten reapertura. Cada cambio exige la versión vigente y crea una fila de auditoría dentro de la misma transacción.

## Migraciones

El proyecto distribuido se inicializa con `infra/schema.sql`. `migrate` aplica `002-accounts.sql` al arrancar, de forma aditiva y repetible sobre el volumen de diciembre. El prototipo SQLite de `main` permanece versionado. La importación de archivos SQLite históricos requiere un procedimiento adicional que conserve sujetos e IDs y defina cuándo publicar eventos de registros históricos.
