# Contexto para Claude

El usuario habla español. Esto resume lo hecho en la rama `lector-y-railway` (diciembre 2026), para no tener que
explicarlo de nuevo.

## Lo más importante: el modelo de detenciones

`detenciones-rss/data/modelo_delitos.joblib` **tiene que cargar y estar subido al volume de Railway**. No está en git:
llega en `datos_para_trabajo.zip`, que se extrae en la raíz de este repositorio.

1. Comprobar que carga (Python 3.14 y `pip install -r requirements.txt`):
   `python -X utf8 -c "import joblib; joblib.load('detenciones-rss/data/modelo_delitos.joblib'); print('carga OK')"`
2. Subirlo (con el proyecto de Railway enlazado y el volume creado):
   `railway volume files upload detenciones-rss/data/modelo_delitos.joblib /detenciones-rss/data/modelo_delitos.joblib`
3. Verificar: `railway volume files list /detenciones-rss/data`, reiniciar el servicio y revisar en los logs que
   detenciones procesa sin el aviso "Falta el modelo".

## Estado

- **Todavía no está desplegado en Railway.** Pasos completos: `railway/SUBIR.md`. Se probó en Linux con Docker, no en
  Railway real.
- Todo correrá en Railway; los `.bat` no importan.
- El usuario quiere, por ahora, sin inicio de sesión (es una prueba): `PANEL_ABIERTO=1`. Los datos tienen nombres de
  personas reales; con usuario y clave se usan `INCIDENTES_WEB_USUARIO` e `INCIDENTES_WEB_CLAVE`.
- El API de alertas ya no funciona: dejar `[api] url` vacío.

## Lo que se hizo

- `lector/`: un solo lector de RSS. Lee cada fuente una vez, pasa las noticias por los cuatro filtros y anota dónde
  quedó cada una (`python -X utf8 -m lector marcas`). Cada 15 minutos abre un proceso que lee y se cierra.
  No usar a la vez que los buscadores de cada carpeta.
- Railway: `Dockerfile`, `railway/iniciar.py` (panel y lector en un servicio, datos en el volume), página
  `/descargas`, variable `RSS_FEEDS`.
- Protestas: modelo **provisional** en `protestas-rss/data/referencial/` (aún no se implementa del todo; el motivo
  acierta poco).

## PostgreSQL

Lo aprobado sube a una base local además del Excel. Estado, diferencias con el esquema y pendientes:
`docs/POSTGRESQL.md`.

## Siguiente paso

Precisión y repetidas: plan y casos vistos en `docs/MEJORAS.md`.

## Cuidados

- El repositorio es **público**. No subir Excel, modelos, datos de entrenamiento ni la dirección del feed.
  Si al extraer el ZIP los tres `config` con el feed salen como modificados, no incluirlos en commits.
- Cuando Railway esté funcionando, los Excel buenos son los del volume: no volver a subirlos encima.

## Pruebas

`python -X utf8 -m unittest discover -s comun/tests -t .` (igual con `front/tests`, que pide `httpx2`, y
`lector/tests`). En cada módulo: `PYTHONPATH=src python -X utf8 -m unittest discover -s tests`.
