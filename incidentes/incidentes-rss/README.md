# Incidentes RSS

Automatización independiente de Alertas Protecta. Clasifica y registra únicamente
accidentes vehiculares en la tabla `Tabla1` de la hoja `INCIDENTES`.

## Cómo está organizado

- `dominio/` define el incidente, la cobertura y la comparación entre reportes.
- `aplicacion/` ejecuta el ciclo y declara los puertos para clasificar, geocodificar y guardar.
- `infraestructura/` implementa RSS.app, OpenAI, catálogo y geocodificación, SQLite y Excel.
- `__main__.py` conecta el flujo y ofrece los comandos de ejecución.

## Configuración local

Desde la carpeta `incidentes-rss`, instala el proyecto con Python 3.11 o posterior:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m incidentes_rss --verificar
.\.venv\Scripts\python.exe -m incidentes_rss --verificar-conexion
```

La configuración inicial cubre todo Áncash con el prefijo UBIGEO `02`, usa el
paquete de Áncash de Alertas Protecta y apunta a `../BD_Incidentes.xlsx`.
En `config/automatizacion.toml`, puedes sustituir el paquete por una URL XML
de RSS.app o elegir cobertura por prefijos de 2, 4 o 6 dígitos.

La ejecución lee `OPENAI_API_KEY` del entorno. Con paquetes de la API también
lee `RSS_API_KEY` y `RSS_API_SECRET`. Conserva esas claves fuera del TOML
y de SQLite. El modelo es local (`[modelo] nombre = "local"`), sin servicios de IA de pago. La búsqueda web de seguimiento está en pausa.
Antes de activar una tarea de Windows, verifica que su cuenta tenga acceso
al Excel, al entorno Python y a las variables necesarias.

```powershell
.\.venv\Scripts\python.exe -m incidentes_rss --consultar
# Ciclo continuo: recorre el RSS, procesa y descansa 5 minutos
.\.venv\Scripts\python.exe -m incidentes_rss --continuo
.\.venv\Scripts\python.exe -m incidentes_rss --estado
.\.venv\Scripts\python.exe -m incidentes_rss --revision
.\.venv\Scripts\python.exe -m incidentes_rss --reprocesar "<enlace>"
```

## Tareas de Windows

La sección `[busqueda]` delimita las fechas inclusivas de consulta en Lima.
Cuando se conoce la fecha del accidente, el hecho también debe estar dentro
de ese periodo. Al vencer la ventana se detienen las consultas RSS.

Para mantener la consulta y el panel activos sin una sesión de usuario, ejecuta
`.\registrar_segundo_plano.ps1` desde PowerShell elevado. Registra el ciclo
continuo y el panel en `127.0.0.1:8000` desde el arranque de Windows bajo
Servicio local, y retira la antigua tarea de captura. El ciclo consulta el RSS,
procesa, descansa `ciclo.espera_minutos` (5) y repite; una tarea lo vuelve a
lanzar si se detiene. Obtiene las variables de producción de la cuenta
que registra la tarea y las guarda cifradas, con acceso restringido al equipo.
Vuelve a ejecutar el registro si se renuevan las claves.

`registrar_tareas.ps1` registra dos tareas. El ciclo continuo de consulta arranca
al iniciar sesión y se relanza si se detiene. El llenado comprueba la agenda cada 5 minutos y
exporta una sola vez por día habilitado, a partir de la hora configurada en Lima.
Si Excel está bloqueado, vuelve a intentar ese mismo día. Si la PC se enciende
después de la hora, el llenado puede ejecutarse ese día al iniciar sesión.

Define `dias` y `hora` en la sección `[llenado]` del TOML. Por ejemplo:

```toml
[llenado]
dias = ["lunes", "miércoles", "viernes"]
hora = "08:30"
```

El llenado requiere un día y hora habilitados y una autorización expresa en
`fecha_autorizada = "AAAA-MM-DD"`, válida solo para esa fecha en Lima.
Déjala vacía hasta recibir autorización. La tarea programada y `--solo-exportar`
aplican la misma condición. Aprobar desde el panel deja el incidente en cola.

```powershell
.\registrar_tareas.ps1
```

Para ejecutar las tareas desde el arranque de Windows antes de iniciar sesión,
regístralas con `.\registrar_tareas.ps1 -Credencial (Get-Credential)` desde
PowerShell. Usa una cuenta de Windows con acceso al proyecto, al Excel y a las
variables indicadas. Los diagnósticos quedan en `logs/rss.log` y
`logs/llenado.log`.

## Clasificación y escritura

La consulta crea un registro pendiente de revisión en SQLite. El llenado
exporta solo los registros aprobados y los marca como **Subido** después de
confirmar la escritura en Excel. Los incidentes ya exportados conservan su
estado cuando se incorpora la revisión manual a una base existente.

Cada enlace nuevo pasa por el clasificador. El sistema compara la fecha, la
ubicación y detalles identificadores para vincular varias noticias al mismo
hecho. Las coincidencias dudosas quedan para revisión. El proceso también vuelve
a clasificar una publicación vinculada a un incidente pendiente si cambia el
texto del RSS (se ignoran espacios, mayúsculas, tildes y puntuación). Solo los
incidentes pendientes incorporan datos nuevos. SQLite conserva el enlace y los
datos extraídos de cada reporte. Las discrepancias sobre el lugar puntual
quedan para revisión y en Excel se conserva la ubicación general. Si hay un
lugar puntual corroborado, se incluye en el título de la fila.

La búsqueda web está en pausa (`modelo = ""`). Si se configura, en cada turno de
15 minutos el modelo de `[seguimiento]`
busca otras notas en los portales de `rss.dominios_original` para los incidentes
incompletos durante sus primeros siete días como pendientes, contando el día
del registro. Un incidente está completo cuando tiene fecha del hecho, distrito
y coordenadas exactas verificadas y la ubicación está libre de discrepancias.
Las coordenadas de referencia o administrativas se pueden exportar con su
precisión indicada. Una vez completo el registro o vencido el plazo, queda en
espera del llenado según la agenda y conserva los datos obtenidos. La búsqueda
descarga las notas y verifica que describan el mismo hecho antes de incorporar
datos. Si el servicio falla, puede reintentar en el siguiente ciclo dentro del plazo.

Si falta la fecha del hecho de un accidente identificado, se conserva la fecha de
publicación como referencia y se muestra el incidente con la fecha por confirmar.
**Por aclarar** muestra publicaciones ya clasificadas como accidentes
vehiculares a las que les faltan datos para ubicar, fechar o vincular el hecho.
Los historiales importados del Excel ayudan a detectar publicaciones repetidas.
La pestaña visible conserva las diez columnas y una pestaña oculta guarda los
IDs internos que permiten confirmar una exportación después de un corte.

Si se abre el archivo en Excel, el nuevo incidente queda en SQLite hasta que
pueda escribirse. El exportador modifica únicamente las partes XML que necesita
para ampliar la tabla y registrar los IDs. El resto de las partes del libro,
como gráficos, extensiones y XML personalizado, se copia sin cambios.

## Revisión manual y agente

Cada incidente aparece una vez en la bandeja, con todas las publicaciones
vinculadas. La revisión manual se puede probar desde PowerShell.

Los hallazgos de una búsqueda web se pueden incorporar mediante
`--cargar-hallazgos archivo.json`. El archivo contiene una lista con un objeto
por accidente. Indica `titulo`, `departamento` y, cuando se conozcan,
`provincia`, `distrito` y `lugar`. En `fuentes` incluye los objetos con
`enlace`, `titulo`, `descripcion`, `fecha_publicacion` y `fuente`.
La fecha de publicación queda visible como referencia y la fecha del hecho
queda por confirmar antes de la aprobación.

```powershell
.\.venv\Scripts\python.exe -m incidentes_rss --bandeja
.\.venv\Scripts\python.exe -m incidentes_rss --ver-incidente ID
.\.venv\Scripts\python.exe -m incidentes_rss --sugerir-correccion ID lugar
.\.venv\Scripts\python.exe -m incidentes_rss --guardar-revision revision.json
.\.venv\Scripts\python.exe -m incidentes_rss --proponer-mejora
```

`--ver-incidente` devuelve la versión vigente, los campos, los motivos
sugeridos, las fuentes, el historial y las sugerencias del agente. Usa el ID y
la versión devueltos al preparar el JSON. Si todo está bien, usa
`"accion": "aprobar"` y omite `campos`. Para corregir y aprobar en el mismo
paso, incluye los cambios:

```json
{
  "incidente": "ID",
  "version": 0,
  "accion": "aprobar",
  "revisor": "Ana",
  "campos": {
    "lugar": {
      "motivo": "Se tomó el destino en vez del lugar del hecho",
      "valor": "Puente de Recuay"
    },
    "coordenadas": {
      "motivo": "La fuente no confirma un punto exacto",
      "valor": null
    }
  }
}
```

Usa `"accion": "corregir"` para guardar una revisión abierta. Un campo con
motivo y sin `valor` queda por resolver. Con `"valor": null` confirmas que el
dato opcional debe quedar vacío. Para coordenadas corregidas, el valor es un
objeto con `latitud`, `longitud`, `fuente` y `precision` (`exacta`,
`referencia` o `administrativa`). Si dispones de una cita, agrega `enlace` y
`evidencia` al campo correspondiente. Usa `"accion": "descartar"` con un
`motivo` general para cerrar un incidente que no corresponde exportar.

El agente usa el modelo configurado en `[modelo]` y `OPENAI_API_KEY`. Puedes
añadir criterios propios en `[revision]` con `reglas = ["tu criterio"]`.
Las correcciones confirmadas sirven de ejemplos para futuras sugerencias
del mismo campo. El agente cita una fuente vinculada para cada corrección
que propone, y el revisor decide el valor final. `--proponer-mejora` devuelve
un cambio para evaluar y los ejemplos del historial que lo sustentan.

## Panel web

Desde `incidentes-rss`, instala el extra web y ejecuta el panel local:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[web]"
.\.venv\Scripts\python.exe -m uvicorn incidentes_rss.web.app:app --host 127.0.0.1 --port 8000
```

Abre [el panel local](http://127.0.0.1:8000/). Usa la bandeja para filtrar
incidentes, abre un caso para revisar sus fuentes y confirma el registro cuando
esté listo. Cada campo se puede corregir desde su ficha. Las decisiones
aparecen en **Historial**. La página **Agente IA** analiza las correcciones
confirmadas y muestra las propuestas para evaluación.

La bandeja se actualiza en vivo cuando la consulta RSS guarda una novedad en
SQLite. El navegador conserva los filtros y las fichas abiertas.

En este espacio de trabajo, si el entorno se creó sin pip, instala el extra
con `..\.incident-tools\uv.exe pip install --python .\.venv\Scripts\python.exe -e ".[web]"`.

El panel usa FastAPI, Jinja2 y HTMX. El router en `web/router.py` reúne
bandeja, revisión y agente. Sus funciones reutilizan los casos de uso de la
aplicación Python y el repositorio SQLite que usa la automatización.

Para alojarlo en un servidor, ejecuta Uvicorn detrás de HTTPS y configura
`INCIDENTES_WEB_USUARIO`, `INCIDENTES_WEB_CLAVE` y `OPENAI_API_KEY` en su
entorno. Sin credenciales web, el panel admite conexiones de loopback.
`INCIDENTES_CONFIG` permite indicar la ruta al TOML. Ubica SQLite en un disco
persistente del mismo equipo que ejecuta el panel y la automatización.

La fotografía de portada se generó con ImageGen a partir de una vista aérea
panorámica de la Cordillera Blanca de Áncash al anochecer, con cumbres nevadas
concentradas a la derecha, neblina en los valles y tonos índigo y lavanda.

## Fuentes geográficas

- `data/ubigeo.csv` contiene la selección de código, departamento, provincia y
  distrito del catálogo normalizado [Peru-maps](https://github.com/Rodasluis/Peru-maps),
  cuya fuente declarada es el SISCONCODE del INEI.
- Para topónimos puntuales, el adaptador puede consultar el [Nomenclátor del IGN](https://www.idep.gob.pe/geoportal/rest/services/SERVICIOS_IGN/TOPONIMIA_25K/MapServer/0)
  y contrastar los resultados con [límites distritales](https://gisem.osinergmin.gob.pe/serverosih/rest/services/Cartografia/LIMITES_DISTRITALES/MapServer/0).
- `data/referencias.csv` admite puntos verificados de fuentes como el
  [Inventario Vial Básico del MTC](https://portal.mtc.gob.pe/transportes/caminos/vial.html).
  En `tipo`, usa `lugar` para un nombre puntual o `ruta` para un código de ruta
  con kilometraje. Usa UBIGEO distrital de seis dígitos para esos puntos.
  El tipo `administrativo` admite códigos de dos, cuatro o seis dígitos.
  El catálogo incluye las capitales de Áncash como puntos representativos.
  [INEI, Compendio Estadístico Áncash 2025](https://www.inei.gob.pe/media/MenuRecursivo/publicaciones_digitales/Est/CompDptal2025/Ancash2025.pdf)

Se usa primero un punto verificable del hecho, después una referencia cercana y
finalmente un punto de la jurisdicción confirmada. Excel identifica las
coordenadas de referencia y las administrativas. El campo Distrito conserva
la jurisdicción sustentada por el artículo.

## Cómo se busca el punto

Se prueba en este orden y se detiene en el primer resultado: coordenadas
publicadas, hito kilométrico, lugar verificado del catálogo, intersección de dos
vías, lugar, referencia, extremos del tramo, centro poblado, calle urbana y, por
último, la jurisdicción.

- Un nombre sin resultado se reintenta sin expresiones como "sector de",
  "peaje de" o "al sur del".
- Los candidatos se filtran por distrito antes de decidir si hay ambigüedad.
- Con varios puntos posibles, `selector_modelo` pide al modelo de `[modelo]` que
  elija uno según la noticia o que se abstenga. El modelo no genera coordenadas.
- Solo las coordenadas publicadas, el catálogo local y los hitos exactos pueden
  quedar como `exacta`. Las fuentes externas quedan como `referencia`, por lo que
  el seguimiento diario de esos casos continúa.
- Entre dos hitos separados por 5 km o menos, el punto se interpola. Para usarlo,
  agrega filas `ruta` en `data/referencias.csv`.

`referencias.csv` incluye los postes de la PE-1N en Áncash (inventario vial del
MTC, setiembre 2016). Llevan `precision = referencia`. "Panamericana Norte" se
reconoce como PE-1N. Las tareas abiertas están en [pendientes](docs/geocodificacion/pendientes.md).

### OpenStreetMap

Está desactivado (`consultar_osm = false`). Antes de activarlo, lee la
[política de Nominatim](https://operations.osmfoundation.org/policies/nominatim/):
máximo absoluto de una consulta por segundo, 4 por minuto para tareas
periódicas, identificación de la aplicación, caché obligatoria y atribución
"© colaboradores de OpenStreetMap". Desaconseja las consultas periódicas y el
servicio puede retirar el acceso. El cliente espera `intervalo_osm` segundos
entre consultas y guarda las respuestas 30 días en `data/cache_osm.sqlite3`.
Para uso continuo, cambia `url_nominatim` a un proveedor o instancia propia.
Las intersecciones usan [Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API),
que tiene sus propios límites.

### Medir los resultados

```powershell
.\.venv\Scripts\python.exe herramientas\evaluar_geocodificacion.py --pendientes
.\.venv\Scripts\python.exe herramientas\evaluar_geocodificacion.py --verificados data\evaluacion_ancash.csv --sin-catalogo
```

Ninguno modifica la base. Agrega `--osm` o `--selector` para comparar. Amplía
`data/evaluacion_ancash.csv` con casos cuyo punto esté verificado.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

La prueba de exportación trabaja sobre una copia temporal del Excel de la
oficina y simula el clasificador. Comprueba el bloqueo, la reanudación, los
duplicados entre dos medios y la conservación de las partes del libro.
