# Sostenibilidad tecnológica

La consolidación geométrica reduce marcadores repetidos. Los índices GiST y las claves por usuario evitan búsquedas geográficas sin índice y escrituras repetidas. La bandeja y la vista de reportes devuelven hasta 100 registros. Las aplicaciones tienen límites de memoria y CPU, y Prometheus retiene 24 horas de series. El muestreo permite disminuir exportación a Jaeger.

El dashboard permite observar CPU y memoria residentes por proceso. La versión aún abre conexiones SQL sin pool en cada operación. Los workers realizan polling, por lo cual puede evaluarse un ajuste del intervalo frente a latencia de alertas. Se parte de una instancia de cada dependencia. No se midió consumo de energía ni ahorro eléctrico.
