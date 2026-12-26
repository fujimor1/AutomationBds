# Cómo estaba estructurado antes

Estado del proyecto antes de separar homicidios, detenciones y protestas por capas (25 y 26 de diciembre de 2026).
Funcionaba bien; se guarda como referencia y para poder volver. Está completo en el commit `1483691`,
en la rama `arquitectura-modulos`.

## Vista general

```
AutomationBds/
  front/             las páginas de las cuatro BD (antes estaban en incidentes_rss/web)
  comun/             flujo compartido por homicidios, detenciones y protestas
  incidentes/        proyecto con su propio flujo y sus capas
  homicidios-rss/    \
  detenciones-rss/    > un adaptador cada uno, sobre comun/
  protestas-rss/     /
  bds/               los Excel
```

```
RSS -> comun/fuentes -> comun/servicio -> adaptador del módulo -> SQLite -> revisión en el front -> Excel
```

Cada módulo leía el RSS por su cuenta, cada 5 minutos, y tenía su propia base SQLite.

## comun/

| Archivo | Qué hacía |
|---|---|
| `cli.py` | Comandos `encender`, `consultar`, `continuo`, `panel`, `llenar`, `resumen` |
| `fuentes.py` | Feeds, paquetes de RSS.app, API de alertas y CSV |
| `servicio.py` | El flujo: consultar, guardar, corregir y llenar el Excel |
| `almacen.py` | Casos, historial y ciclos en SQLite |
| `alimentar.py`, `repetidas.py` | Completar un caso con otras fuentes; posibles repetidas |
| `revision.py` | Reglas de revisión que usa el front |
| `excel_tabla.py` | Escribir en el Excel sin duplicar filas (hoja oculta de control) |
| `pagina_web.py`, `panel.py` | Leer la noticia en su medio; panel simple y API |

## Los módulos

| Módulo | `adaptador.py` | `dominio/` | `aplicacion/` | `infraestructura/` |
|---|---|---|---|---|
| Incidentes | No usaba | Sí | Sí, con `puertos.py` | Sí |
| Homicidios | 157 líneas | Sí | Solo `duplicados.py` | Sí |
| Detenciones | 163 líneas | Sí | No tenía | Sí |
| Protestas | 244 líneas | Sí | No tenía | Sí |

En los tres últimos, el adaptador hacía casi todo: cargar el modelo, leer la BD, procesar la noticia, comparar casos,
completar, corregir, validar y armar la fila del Excel.

## Qué se movió

| Antes, en `adaptador.py` | Ahora |
|---|---|
| `procesar` | `aplicacion/procesar_publicacion.py` |
| `campos`, `corregir`, `validar` | `aplicacion/revisar_caso.py` |
| `bloques`, `contrastar`, `mejora` y similares | `aplicacion/completar_caso.py` |
| `mismo_hecho`, `posible_repetida` | `dominio/repetidas.py` |
| `fila` | `infraestructura/fila_excel.py` |
| Descargar la página original | `PaginaOriginal`, en `comun/pagina_web.py` |

Otros traslados:

- Homicidios: `aplicacion/duplicados.py` pasó a `dominio/repetidas.py`, y la detección de varias víctimas a `dominio/victimas.py`.
- Detenciones: `unidad_de` pasó de `infraestructura/ubicar.py` a `dominio/unidades.py`.
- Protestas: los motivos pasaron a `dominio/motivos.py`, y el título y las palabras a `dominio/titulos.py`.

Después, `comun/` se ordenó en `dominio/`, `aplicacion/` e `infraestructura/`, con los mismos nombres de archivo, y se
unificaron los repetidos (`normalizar.py`, `lugares.py`, `texto.py`). Ver `ARQUITECTURA.md`.

**No cambiaron** las reglas, la configuración, los Excel ni los `ENCENDER.bat`. A las bases SQLite de `comun/` se les
agregó una tabla y dos columnas, que el código anterior ignora.

## Cómo volver

Primero cierra las ventanas encendidas y guarda en un commit lo que esté pendiente: estos comandos reemplazan el código.
No tocan las bases, los modelos ni los Excel, porque no están en git.

Todo el sistema como estaba. Va junto, porque los módulos y el front dependen de `comun/`:

```
git restore --source=1483691 --staged --worktree -- comun front incidentes homicidios-rss detenciones-rss protestas-rss
```

Solo mirar cómo era un archivo, sin cambiar nada:

```
git show 1483691:protestas-rss/src/protestas_rss/adaptador.py
```
