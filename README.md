# AutomationBds

Tres automatizaciones que leen noticias, las clasifican con modelos propios (sin servicios de IA externos), las
muestran en un panel para revisarlas y, solo cuando una persona confirma, las escriben en un Excel.

| Carpeta | Qué registra | Panel | Escribe en |
|---|---|---|---|
| `incidentes/` | Accidentes e incidentes | 8000 | `bds/BD_Incidentes.xlsx` |
| `homicidios-rss/` | Homicidios en Áncash | 8101 | `bds/BD_Homicidios.xlsx` |
| `detenciones-rss/` | Detenciones en Áncash | 8102 | `bds/BD_Detenciones.xlsx` |
| `comun/` | RSS, panel, API y escritura en Excel de homicidios y detenciones | | |

## 1. Lo que NO está en el repositorio (cópialo a mano)

| Qué | Dónde va | Para qué |
|---|---|---|
| Los tres Excel | `bds/` | La base que se llena y de donde se aprende |
| `modelo_delitos.joblib` | `detenciones-rss/data/` | Se puede volver a generar (paso 3) |
| `modelo_homicidios.joblib` y `data/entrenamiento/` | `homicidios-rss/data/` | Clasificar homicidios |
| `modelo_accidentes.joblib` | `incidentes/incidentes-rss/data/` | Clasificar incidentes |
| `python/` y `paquetes/` | `incidentes/` | Instalador sin internet de incidentes |
| Direcciones de los feeds y del API | `config/` de cada proyecto | De dónde salen las noticias |

No subas estos archivos: tienen nombres de víctimas y detenidos, o claves. `.gitignore` ya los excluye.

## 2. Requisitos (homicidios y detenciones)

Python 3.11 o más nuevo, en Windows:

```
pip install scikit-learn==1.9.1 joblib openpyxl lxml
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
python -X utf8 -m unittest comun.tests.test_flujo
cd detenciones-rss && set PYTHONPATH=src && python -X utf8 -m unittest discover -s tests
```

(lo mismo en `homicidios-rss` y en `incidentes/incidentes-rss`).

## Limitaciones conocidas

- Detenciones deja pasar noticias que no son detenciones; banda, número de detenidos y sexo salen de reglas simples.
- Homicidios puede tomar como de Áncash noticias de otra región y no siempre saca el nombre.
- Varias coordenadas son de la calle, la plaza o el distrito, no del punto exacto.

Datos de mapas © colaboradores de OpenStreetMap (ODbL).
