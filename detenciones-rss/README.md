# detenciones-rss — detenciones en Áncash

Flujo (igual que incidentes-rss): RSS cada 5 minutos -> ¿es una detención? -> delito -> solo Áncash -> lugar y
coordenadas -> banda, detenidos y autoridad -> marca repetidas (también contra la BD) -> panel de revisión ->
al confirmar, escribe en `bds/BD_Detenciones.xlsx` (hoja DETENCIONES), con respaldo previo en `data/respaldos_excel`.

`ENCENDER.bat` hace todo (panel en http://127.0.0.1:8102). Por separado, con `set PYTHONPATH=src`:
`python -X utf8 -m detenciones_rss <comando>`: `encender`, `consultar` (`--csv archivo.csv`), `continuo`, `panel`,
`llenar --revisor NOMBRE`, `resumen`. Fuentes, fechas y puerto: `config/config.toml`. Lo común está en `../comun`.

- `python -X utf8 herramientas\entrenar_clasificador.py` reentrena el modelo de delitos y muestra cuánto acierta.
- `python -X utf8 -m unittest discover -s tests` corre las pruebas.

## Qué se revisa siempre en el panel

Banda, número de detenidos y sexo salen de reglas simples sobre el texto; la banda solo si se la nombra como banda u
organización, o entre comillas. La detección de "es una detención" es por palabras clave y deja pasar noticias ajenas.
Para aprobar hace falta: delito, fecha, y que hombres más mujeres sumen los detenidos.

## Datos de entrenamiento

Se entrena con `DESCRIPCION` y `DELITO` de la BD (normalizado en `dominio/delitos.py`; TIE se cuenta como TIAF y
sicariato como homicidio).

## Alcance

Solo clasifica EXTORSIÓN, TID, TIAF, HURTO, ROBO y HOMICIDIO. Si ninguno llega al 50 %, responde PENDIENTE.
Los demás delitos quedan para más adelante.

## Lugar y coordenadas (solo Áncash)

`infraestructura/ubicar.py`: otra región se descarta; sin lugar reconocible queda PENDIENTE.

1. Si la noticia dice la calle o referencia de la detención: esa coordenada (catálogo y calles de incidentes-rss).
2. Si no: la de la unidad a la que fueron llevados (DEPINCRI, comisaría, PNP), según la usada en la BD.
3. Si tampoco hay punto de la unidad: el habitual del distrito.

La columna `origen` dice cuál fue.

Las sedes policiales están en `data/sedes_policiales.csv` y mandan sobre los puntos de la BD. Salen del
prontuario de comisarías de la REGPOL Áncash, de OpenStreetMap (© colaboradores, ODbL) y de dos direcciones de
DEPINCRI (la de Huaraz, de un directorio de terceros). La columna `precision` dice qué tan exacto es cada punto:
varios son el de la calle o la plaza, no el de la puerta. Se pueden corregir a mano;
`herramientas/construir_sedes.py` vuelve a generar el archivo y pisa esos cambios.

Aproximaciones: DIVINCRI usa la sede de la DEPINCRI del distrito; si una unidad no tiene sede conocida en el
distrito, se usa la comisaría principal.
