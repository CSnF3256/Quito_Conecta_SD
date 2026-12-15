# Pruebas

```powershell
python -m pip install -r requirements-distributed.txt pytest
python -m pytest -q
python lab/check_frontend.py
$env:QC_TEST_URL = 'http://127.0.0.1:8000'
$env:QC_TEST_JAEGER_URL = 'http://127.0.0.1:16686'
python -m pytest -q
```

La primera ejecución cubre unidades y permite omitir la integración. La segunda usa Compose con observabilidad e inspecciona un trace ID real en Jaeger. Los casos de partición, caída, reentrega y concurrencia viven en `lab/run.py`. Ejecuta ese guion sobre un proyecto nuevo local. La prueba de 30 min permanece separada del piloto y se selecciona con `--seconds 1800`. El informe original de diciembre conserva sus propios resultados históricos.

GitHub Actions valida sintaxis, unidades, JavaScript y configuración Compose. Se construye la imagen Gateway. Las pruebas de integración usan un entorno local cuando se seleccionan por variables.
