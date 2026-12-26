# protestas-rss — protestas en Áncash

Mismo flujo que las otras BD: RSS cada 5 minutos -> ¿es una protesta que ya se da? -> solo Áncash -> fecha, lugar y
coordenadas -> motivo, quién protesta y los siete criterios de puntaje -> junta las repetidas -> panel de revisión ->
al confirmar, escribe en `bds/BD_RegistroProtestas.xlsx` (tabla `Tabla3`), con respaldo previo en `data/respaldos_excel`.

`ENCENDER.bat` hace todo (panel en http://127.0.0.1:8103). Por separado, con `set PYTHONPATH=src`:
`python -X utf8 -m protestas_rss <comando>`: `encender`, `consultar` (`--csv archivo.csv`), `continuo`, `panel`,
`llenar --revisor NOMBRE`, `resumen`. Fuentes, fechas y puerto: `config/config.toml`. Lo común está en `../comun`.

- `python -X utf8 herramientas\entrenar_clasificador.py` reentrena los modelos y muestra cuánto aciertan.
- `python -X utf8 -m unittest discover -s tests` corre las pruebas.

## La BD original no se toca

`protestas-rss/BD_RegistroProtestas.xlsx` es el original y no se escribe nunca. Los casos van a la copia de `bds/`, con
su mismo formato, columnas (tal como están escritas) y fórmulas. No se corrige ninguna fila que ya exista.

## Reglas

- Un anuncio o convocatoria no cuenta: solo la protesta que ya se da.
- Si dura varios días se registra una vez, el primer día. Las noticias siguientes (hasta 7 días) quedan como repetidas y
  pueden completar un dato que faltaba.
- Si la noticia no dice un dato, va el valor más bajo y la nota del caso lo avisa. No se analizan fotos ni videos.
- El lugar es donde protestan, no de dónde vienen. Si se dedujo (sede de una institución, procedencia), la nota lo dice.

## Qué revisar en el panel

El motivo es lo menos seguro: el modelo acierta menos de la mitad de las veces. Los demás criterios salen de reglas sobre el texto.
Para aprobar hacen falta fecha, motivo, provincia, distrito y coordenadas.

## Datos de entrenamiento

Los titulares de la BD, noticias del RSS sin relación, `data/entrenamiento/etiquetas_rss.csv` (etiquetadas por el
asistente, conviene que una persona las revise) y lo aprobado o rechazado en el panel, que pesa el triple.
