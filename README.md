# AutomationBds

Cuatro automatizaciones que leen noticias, las clasifican con modelos propios (sin servicios de IA externos), las
muestran en un panel para revisarlas y, solo cuando una persona confirma, las escriben en un Excel.

Las cuatro se revisan en el mismo front: `front/ENCENDER.bat`, http://127.0.0.1:8000.

| Carpeta | Qué registra | En el front | Escribe en |
|---|---|---|---|
| `front/` | Las páginas de revisión de las cuatro BD | | |
| `incidentes/` | Accidentes e incidentes | `/` | `bds/BD_Incidentes.xlsx` |
| `homicidios-rss/` | Homicidios en Áncash | `/homicidios` | `bds/BD_Homicidios.xlsx` |
| `detenciones-rss/` | Detenciones en Áncash | `/detenciones` | `bds/BD_Detenciones.xlsx` |
| `protestas-rss/` | Protestas en Áncash | `/protestas` | `bds/BD_RegistroProtestas.xlsx` |
| `comun/` | RSS, API y escritura en Excel de homicidios, detenciones y protestas | | |

Cómo está hecho y qué pasa si algo falla: `docs/ARQUITECTURA.md`. Cómo era antes: `docs/ESTRUCTURA_ANTERIOR.md`.
Cómo va la búsqueda de cada BD: http://127.0.0.1:8000/estado

## 1. Lo que NO está en el repositorio (cópialo a mano)

| Qué | Dónde va | Para qué |
|---|---|---|
| Los cuatro Excel | `bds/` | La base que se llena y de donde se aprende |
| `modelo_delitos.joblib` | `detenciones-rss/data/` | Se puede volver a generar (paso 3) |
| `modelo_homicidios.joblib` y `data/entrenamiento/` | `homicidios-rss/data/` | Clasificar homicidios |
| `modelo_accidentes.joblib` | `incidentes/incidentes-rss/data/` | Clasificar incidentes |
| `python/` y `paquetes/` | `incidentes/` | Instalador sin internet de incidentes |
| Direcciones de los feeds y del API | `config/` de cada proyecto | De dónde salen las noticias |

No subas estos archivos: tienen nombres de víctimas y detenidos, o claves. `.gitignore` ya los excluye.

## 2. Requisitos

Python 3.11 o más nuevo, en Windows:

```
pip install scikit-learn==1.9.1 joblib openpyxl lxml fastapi jinja2 python-multipart uvicorn
```

Un modelo `.joblib` solo abre con la versión de scikit-learn con que se creó.

## 3. Configurar

En `config/config.toml` de `homicidios-rss` y de `detenciones-rss`:

```toml
[rss]
feeds = ["https://rss.app/feeds/TU_FEED.xml"]   # o bundles = ["ID"]
[busqueda]
desde = "2026-12-10"    # fecha de publicación; vacías = últimos 3 días
hasta = "2026-12-31"
[web]
origenes = []           # direcciones del front, p. ej. ["http://localhost:3000"]
```

Con paquetes (`bundles`) se necesitan las variables de entorno `RSS_API_KEY` y `RSS_API_SECRET`.
El API de alertas (`[api] url`) necesita `ALERTAS_API_TOKEN`. Nunca escribas las claves en los archivos.

Generar el modelo de detenciones, con la BD ya copiada:

```
cd detenciones-rss
python -X utf8 herramientas/entrenar_clasificador.py
```

## 4. Usar

En Railway: `railway/SUBIR.md`. Los `.bat` son solo para usarlo en una PC con Windows.

- Revisar: `front/ENCENDER.bat` abre las cuatro BD en http://127.0.0.1:8000. El front muestra y guarda, no busca noticias.
- Buscar noticias con un solo lector para las cuatro BD: `lector/ENCENDER.bat` (no lo uses a la vez que los
  buscadores de cada carpeta). Cada 15 minutos se carga, lee y se cierra para liberar memoria. Lee cada fuente de los `config.toml` una vez, la pasa por los cuatro filtros y anota
  dónde quedó: `python -X utf8 -m lector marcas`. Con el API de alertas necesita `ALERTAS_API_TOKEN`.
- O por separado: el `ENCENDER.bat` de cada carpeta, o `python -m <modulo> continuo` si no quieres su panel simple.

- Homicidios y detenciones: `ENCENDER.bat` en su carpeta. Revisa el RSS cada 5 minutos y sirve el panel.
- Incidentes: `INSTALAR.bat` una vez (pide el token del API) y luego `ENCENDER.bat`.

En el panel: abrir cada caso, corregir, aprobar o rechazar, y después **Llenar la BD**. Antes de escribir se guarda
un respaldo en `data/respaldos_excel`. Cierra el Excel antes de llenar. Si el Excel tiene un filtro puesto, las filas
nuevas que no cumplan quedan ocultas.

Los cambios en `config.toml` se aplican al volver a encender (homicidios y detenciones).

Para cambiar el puerto: `puerto` en `config.toml`.

## 5. API para el front (homicidios y detenciones)

| Método y ruta | Para qué |
|---|---|
| `GET /api/resumen` | Casos por estado |
| `GET /api/estado` | Última consulta, noticias en cola y fallos |
| `GET /api/campos` | Campos editables |
| `GET /api/casos?estado=por_revisar` | Lista (`aprobado`, `duplicado`, `rechazado`, `exportado`) |
| `GET /api/casos/{id}` | Un caso |
| `POST /api/casos/{id}` | `{"datos": {...}, "estado": "aprobado"}` (o `rechazado`, `por_revisar`) |
| `GET /api/llenado` | Aprobados y `huella` |
| `POST /api/llenado` | `{"huella": "...", "revisor": "..."}` |
| `POST /api/consultar` | Revisar las fuentes ahora |

Los `POST` llevan `Content-Type: application/json`. Solo responde en la misma PC. Incidentes todavía no tiene esta
API, solo sus páginas web.

## 6. Pruebas

```
python -X utf8 -m unittest discover -s comun/tests -t .
python -X utf8 -m unittest discover -s lector/tests -t .
python -X utf8 -m unittest discover -s front/tests -t .     (necesita: pip install httpx2)
cd detenciones-rss && set PYTHONPATH=src && python -X utf8 -m unittest discover -s tests
```

(lo mismo en `homicidios-rss` y en `incidentes/incidentes-rss`).

## Limitaciones conocidas

- Detenciones deja pasar noticias que no son detenciones; banda, número de detenidos y sexo salen de reglas simples.
- Homicidios puede tomar como de Áncash noticias de otra región y no siempre saca el nombre.
- Varias coordenadas son de la calle, la plaza o el distrito, no del punto exacto.

Datos de mapas © colaboradores de OpenStreetMap (ODbL).
