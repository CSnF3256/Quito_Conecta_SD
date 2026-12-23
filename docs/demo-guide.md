# Demostración reproducible

1. Levanta Compose con observabilidad según el README y abre la aplicación.
2. Registra dos ciudadanos ficticios con contraseñas nuevas. Desde el mapa, selecciona el mismo punto con ambas cuentas. Activa las alertas en una de ellas y, si quieres demostrar entrega diferida, guarda su preferencia.
3. Envía dos reportes de la misma categoría. Observa los 202, el marcador consolidado de confianza media y la alerta. Un tercero lleva la confianza a alta.
4. Para probar moderación, registra un usuario ficticio llamado `demo.moderador`. Desde la consola del operador local, otorga el rol y vuelve a iniciar sesión.

```powershell
docker compose -f compose.distributed.yaml exec -T db psql -U qc -d qc -c "UPDATE accounts.users SET role='moderator' WHERE username='demo.moderador'"
```

5. Confirma o resuelve la incidencia desde su fila y abre el historial.
6. En Jaeger abre una traza reciente de Gateway y sigue los spans HTTP, outbox y AMQP. En Grafana abre el dashboard de QuitoConecta.
7. Ejecuta `lab/run.py` en un proyecto aislado para probar caídas y particiones. Conserva su carpeta con CSV y logs. [Guía de pruebas](testing.md)
8. Para cargar puntos ficticios, emite tres JWT de laboratorio con sujetos diferentes a través del README y ejecuta `python lab/seed.py`. Pega los tokens en las solicitudes privadas del script. Los reportes llevan la marca [DEMO].
