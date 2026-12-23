# Seguridad del laboratorio

La aplicación se sirve en el mismo origen y omite CORS permisivo. Gateway escucha solo en loopback. La conexión WebSocket del navegador valida Origin y la primera trama contiene el token y el punto elegido. Los servicios internos, PostgreSQL y RabbitMQ quedan en redes Docker. Los secretos se configuran en variables locales. El archivo .env está ignorado por Git.

Argon2id protege las contraseñas almacenadas. Los JWT web caducan en 30 minutos, incluyen audiencia, emisor y jti, y el Gateway verifica la sesión en PostgreSQL. Cerrar sesión elimina dicha sesión para solicitudes futuras. Un WebSocket abierto en otro navegador puede durar hasta su tiempo de espera o expiración. Los tokens de laboratorio emitidos por CLI conservan compatibilidad y caducan sin revocación por jti.

El registro público crea ciudadanos. Solo el operador local puede asignar los otros roles. Moderadores y administradores tienen permisos de transición comprobados en Incidents. El historial público de estados omite al actor. SQL usa parámetros. Las rutas privadas de reportes y alertas filtran por el sujeto del token.

El límite de Gateway es 16 KiB en escrituras y se aplica un límite por dirección del par a registro, login y POST de reportes. Es un contador por proceso adecuado para este despliegue local. No es un límite distribuido. Jaeger y Grafana se publican solo localmente, con contraseña propia para Grafana. No se activa TLS ni hay aislamiento de roles SQL por servicio. Las ubicaciones guardadas se usan para entrega diferida y el usuario puede revocar su preferencia.
