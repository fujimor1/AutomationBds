# Fuentes de datos

## En uso

| Fuente | Aporta | Límites |
|---|---|---|
| `data/ubigeo.csv` | Códigos de departamento, provincia y distrito | |
| `data/referencias.csv` | Puntos administrativos, 5 lugares y 214 postes | Lo que no está cargado no se encuentra |
| [Topónimos del IGN](https://www.idep.gob.pe/geoportal/rest/services/SERVICIOS_IGN/TOPONIMIA_25K/MapServer/0) | Nombres de lugares | En las pruebas no halló varios sitios puntuales |
| [Límites distritales](https://gisem.osinergmin.gob.pe/serverosih/rest/services/Cartografia/LIMITES_DISTRITALES/MapServer/0) | Validar que un punto caiga en el distrito | Se consulta por internet |

## Postes de la PE-1N

- Documento: `D:\abd\PE-1N Setiembre 2016 (Versión Final).pdf`, inventario vial
  del MTC. Las tablas están en las páginas 80 a 111; Áncash, entre la 85 y la 89.
- Cargados: km 221 a 449. Sin fila: 237, 238, 239, 243, 296, 377, 378, 379, 408,
  426, 433, 435, 436, 437 y 447.
- Etiquetas irregulares recuperadas: 258 (registrado como roto), 336 (escrito
  "Posto") y 425 (con la palabra "Aeropuerto").
- El km 0 de la PE-1N está en el intercambio vial Santa Anita, en Lima.

## Clasificador de Rutas

`D:\abd\D.S. N° 011-2016-MTC.pdf` define códigos y recorridos. En las páginas
revisadas no hay coordenadas ni puntos kilométricos. Hubo modificaciones
posteriores y no se confirmó su vigencia actual.

## Trazado del MTC

En `D:\abd\datos_mtc`, desde la
[página de información espacial](https://portal.mtc.gob.pe/transportes/caminos/normas_carreteras/informacion_espacial.html).
La página no indica licencia.

| Archivo | Contenido |
|---|---|
| `RVN_Eje.zip` | Dibujo de las carreteras, mayormente de 2018 y algunos tramos de 2019. No trae kilómetros; sus valores de medida parecen fechas |
| `RVN_Pt.zip` | Puntos con nombre sobre las rutas, con fuentes de 2017 y 2018. Sin campo de kilómetro |

### Rutas nacionales en Áncash

Longitudes aproximadas según `RVN_Eje.zip`, sin el sentido descendente.

| Ruta | km | Documento de postes |
|---|---|---|
| PE-3N | 513 | Falta |
| PE-1N | 228 | Cargado |
| PE-14C | 225 | Falta |
| PE-14A | 187 | Falta |
| PE-14 | 145 | Falta |
| PE-12A | 135 | Falta |
| PE-3NA | 133 | Falta |
| PE-12B | 106 | Falta |
| PE-16 | 75 | Falta |
| PE-12 | 67 | Falta |
| PE-16A | 42 | Falta |
| PE-1NQ | 34 | Falta |
| PE-14B | 33 | Falta |
| PE-3NE | 16 | Falta |
| PE-14D | 11 | Falta |

## OpenStreetMap

- Datos © colaboradores de OpenStreetMap, licencia ODbL.
- [Política de Nominatim](https://operations.osmfoundation.org/policies/nominatim/):
  máximo absoluto de 1 consulta por segundo, 4 por minuto en tareas periódicas,
  identificación, caché y atribución. Desaconseja consultas periódicas.
- Las intersecciones usan [Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API),
  con límites propios.
- La caché local es `data/cache_osm.sqlite3`.

## Servidor propio de Nominatim

Evita depender del servidor público para las búsquedas. No agrega lugares que
falten en el mapa y no reemplaza a Overpass.

- La [guía oficial](https://nominatim.org/release-docs/latest/admin/Installation/)
  documenta Ubuntu 22.04 y 24.04, con 2 GB de memoria como mínimo.
- Estimación propia para trabajar con holgura: 8 GB de memoria y 30 GB de disco.
- El [mapa de Perú](https://download.geofabrik.de/south-america/peru.html) pesa
  247 MB comprimido.
- Hay una [imagen Docker](https://github.com/mediagis/nominatim-docker)
  comunitaria, sin soporte oficial.

Instalación base, sin probar:

```bash
docker run -d --name nominatim -p 127.0.0.1:8080:8080 \
  -e PBF_URL=https://download.geofabrik.de/south-america/peru-latest.osm.pbf \
  mediagis/nominatim:5.3
```

Si corre en la misma máquina: `consultar_osm = true`,
`url_nominatim = "http://127.0.0.1:8080/search"` e `intervalo_osm = 1`.
