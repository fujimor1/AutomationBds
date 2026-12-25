# Avance al 28 de noviembre de 2026

## Diagnóstico inicial

De los 11 incidentes pendientes de subir, 10 tenían una coordenada aproximada de
distrito o provincia y 1 una referencia. Causas encontradas:

1. El nombre debía coincidir exacto. En el IGN, `sector de Yanac` no devolvía
   resultados y `Yanac` sí; igual con `peaje de Pachacoto` y `Pachacoto`.
2. Se exigía un único homónimo en el departamento antes de mirar el distrito.
3. El catálogo tenía 187 filas administrativas, 5 lugares y ninguna ruta.
4. El clasificador solo separaba `lugar` y `referencia`.
5. Los reintentos no volvían a enviar ruta, kilómetro ni coordenadas publicadas.
6. Una coincidencia por nombre podía quedar como `exacta`.
7. Un fallo al buscar el punto administrativo quedaba en caché.

## Cambios hechos

Las rutas son relativas a `src/incidentes_rss/`.

| Archivo | Cambio |
|---|---|
| `infraestructura/geografia.py` | Nuevo orden de búsqueda, filtro por distrito, intersecciones, interpolación de kilómetros, nombres de ruta y caché solo de aciertos |
| `infraestructura/texto_geografico.py` (nuevo) | Variantes de nombres, compatibilidad y agrupación de puntos |
| `infraestructura/osm.py` (nuevo) | Cliente de Nominatim y Overpass con caché e intervalo mínimo |
| `infraestructura/selector_openai.py` (nuevo) | GPT elige entre candidatos o se abstiene |
| `infraestructura/clasificador_openai.py` y su prompt | Campos `via`, `cruce`, `centro_poblado`, `tramo_desde`, `tramo_hasta` |
| `dominio/incidente.py` | Pistas que se conservan para los reintentos |
| `dominio/deduplicacion.py` | Las pistas nuevas no marcan duplicados dudosos |
| `aplicacion/procesar_publicacion.py` | Guarda las pistas con evidencia literal; ruta, kilómetro y coordenadas conservan sus validaciones |
| `aplicacion/revision_manual.py` | Al corregir la ubicación se borran las pistas automáticas |
| `infraestructura/repositorio_sqlite.py` | Las pistas de varias fuentes no se mezclan |
| `infraestructura/configuracion.py`, `__main__.py` | Opciones nuevas y reintentos completos |

También se agregaron `tests/test_geografia.py`,
`herramientas/evaluar_geocodificacion.py` y `data/evaluacion_ancash.csv`, y se
cargaron los postes en `data/referencias.csv` (con la columna `precision`).

### Cambios de comportamiento

- IGN y OpenStreetMap quedan como `referencia`. El seguimiento diario sigue
  buscando esos casos, con más llamadas.
- `selector_modelo` está activado y hace llamadas a OpenAI cuando hay varios
  candidatos.
- Los incidentes ya guardados no tienen los campos nuevos del clasificador.

## Mediciones

Antes de cargar los postes:

| Prueba | Solo IGN | IGN + OpenStreetMap |
|---|---|---|
| Pendientes que pasan a un punto específico (de 11) | 0 | 0 |
| Casos de referencia con punto específico (de 7) | 1 | 2 |
| Con punto específico a menos de 500 m | 0 | 1 |
| Con punto específico a menos de 2 km | 1 | 2 |

- En los 7 casos se ignoraron los lugares del catálogo local. Sus coordenadas son
  referencias del avance del 24/11, no mediciones de campo. El acierto a 0 m en la
  Plaza de Armas de Caraz probablemente usa la misma fuente.
- La intersección "avenida Marginal / Inca Roca", simulada a mano, no se resolvió:
  OpenStreetMap no devolvió "Inca Roca".

Después de cargar los postes, los 11 pendientes siguen sin cambios. Los 7 casos
de referencia no se volvieron a medir.

| Búsqueda por kilómetro | Resultado |
|---|---|
| Culebras 317, Casma 365, Santa 445 | Poste |
| Huarmey 317.5 y Casma 378 | Interpolado |
| Culebras 365 | Sin resultado: el poste está en Casma |

## Verificación de los postes de 2016

| Comprobación | Resultado |
|---|---|
| Contra el trazado del MTC (2018-2019) | Mediana 0 m, máximo 31 m |
| Contra la PE-1N de OpenStreetMap del 28/11/2026 | Mediana 3 m, 95 % a 6 m o menos, máximo 20 m |
| Street View, revisado por el equipo | km 317, 365 y 445 correctos |

Los contrastes con trazados se hicieron sobre las 213 filas leídas al inicio, sin
el poste 336, recuperado después. Comprueban la posición sobre la carretera y no
la numeración. Los dos datos del MTC pueden venir del mismo levantamiento.

Frente a los puntos usados en la prueba anterior, el poste 317 está a unos 5.7 km
de la capital distrital de Culebras, y el 365 a unos 1.6 km del punto de El
Antival.

## Respaldos

- `D:\abd\respaldo_incidentes-rss_20261128`: antes de los cambios de búsqueda.
- `D:\abd\respaldo_antes_de_postes`: antes de cargar los postes.
