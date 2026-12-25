# Cómo funciona

## Flujo

1. El clasificador (GPT) extrae jurisdicción y pistas literales de la noticia.
2. El buscador prueba las pistas contra las fuentes.
3. Con varios puntos posibles, GPT puede elegir uno o abstenerse. No genera
   coordenadas.
4. Una persona revisa antes de aprobar.

## Orden de búsqueda

Se detiene en el primer resultado.

1. Coordenadas publicadas en la noticia.
2. Ruta y kilómetro.
3. Lugar del catálogo local.
4. Intersección de dos vías (requiere OpenStreetMap).
5. Lugar, referencia, extremos del tramo y centro poblado.
6. Calle urbana.
7. Punto de la jurisdicción.

## Precisión

| Valor | Cuándo |
|---|---|
| `exacta` | Noticia puntual con coordenadas publicadas, lugar del catálogo o kilómetro exacto sin límite de precisión |
| `referencia` | Fuentes externas, interpolaciones, intersecciones y postes de 2016 |
| `administrativa` | Distrito, provincia o departamento |

## Kilómetros

- La ruta y el kilómetro deben figurar en la noticia.
- "Panamericana Norte" y "carretera Panamericana Norte" equivalen a PE-1N. Las
  equivalencias están en `ALIAS_RUTA`, en `geografia.py`.
- Un punto intermedio se calcula en línea recta entre dos postes separados hasta
  5 km. En curvas puede desviarse.
- Al menos uno de los postes usados debe estar en la jurisdicción del incidente.

## Formato de `data/referencias.csv`

```
tipo,nombre,ubigeo,latitud,longitud,fuente,kilometro,precision
```

`tipo`: `administrativo`, `lugar` o `ruta`. En una ruta, `nombre` es el código y
`ubigeo` el distrito de seis dígitos. `precision = referencia` limita un poste
sin verificar; vacío permite `exacta`.

## Configuración

Sección `[geocodificacion]` de `config/automatizacion.toml`:

| Opción | Valor actual | Uso |
|---|---|---|
| `consultar_ign` | `true` | Topónimos y límites |
| `selector_modelo` | `true` | GPT elige entre candidatos |
| `consultar_osm` | `false` | Activa OpenStreetMap |
| `url_nominatim` | servidor público | Cambiar al servidor propio |
| `url_overpass` | servidor público | Intersecciones |
| `intervalo_osm` | `15` | Segundos entre consultas; mínimo 1 |

El modelo está en `[modelo]`: `local`.

## Comandos

El `.venv` actual no arranca en este equipo. Mientras no se recree, las pruebas
se ejecutan así desde `incidentes-rss`, en PowerShell:

```powershell
..\.incident-tools\python\cpython-3.13.18-windows-x86_64-none\python.exe -B -c "import sys,unittest; sys.path[:0]=['src']; sys.path.append('.venv/Lib/site-packages'); unittest.main(module=None, argv=['x','discover','-s','tests'])"
```

Con el entorno recreado:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe herramientas\evaluar_geocodificacion.py --pendientes
.\.venv\Scripts\python.exe herramientas\evaluar_geocodificacion.py --verificados data\evaluacion_ancash.csv --sin-catalogo
```

El evaluador no modifica la base. `--osm` activa OpenStreetMap solo en esa
ejecución y `--selector` usa OpenAI.
