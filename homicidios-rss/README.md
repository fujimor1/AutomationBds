# homicidios-rss — homicidios en Áncash

Flujo (igual que incidentes-rss): RSS cada 5 minutos -> clasificador local -> solo Áncash -> extrae campos y coordenadas
-> marca repetidos (también contra la BD) -> panel de revisión -> al confirmar, escribe en `bds/BD_Homicidios.xlsx`.

`ENCENDER.bat` hace todo (panel en http://127.0.0.1:8101). Por separado, con `set PYTHONPATH=src` y
`python -X utf8 -m homicidios_rss <comando>`: `encender`, `consultar` (`--csv archivo.csv` para una exportación de
RSS.app), `continuo`, `panel`, `llenar --revisor NOMBRE`, `resumen`. Fuentes, fechas y puerto: `config/config.toml`.
El panel, la API y la escritura en Excel están en `../comun`.

Antes de escribir se guarda un respaldo en `data/respaldos_excel`. La BD tiene un filtro por departamento: las filas
de Áncash quedan ocultas hasta quitarlo.

## Cómo entiende una noticia (igual que incidentes-rss)

1. El modelo (`data/modelo_homicidios.joblib`) da una probabilidad a partir de los primeros 400 caracteres.
2. Se combina con frases clave (`dominio/reglas.py`): frase y 50 % o más = homicidio; frase o 75 % o más = revisar; lo demás se descarta.
3. El lugar se reconoce con `data/ubigeo.csv` (`dominio/lugares.py`), sin confundir hospital o destino con el lugar del hecho.
4. Lo aprobado o rechazado en el panel pesa el triple al reentrenar: `python -X utf8 herramientas/entrenar_clasificador.py`.

`data/entrenamiento/etiquetas_ia.csv` son etiquetas puestas por un asistente de IA, no revisadas por una persona.
Lo que se escriba en la columna `es_homicidio` de `por_revisar_abd.csv` tiene prioridad.

Pruebas: `python -X utf8 -m unittest discover -s tests` (con `PYTHONPATH=src`).
