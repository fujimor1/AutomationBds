"""Sube lo exportado a PostgreSQL. Se puede repetir: lo que ya está no se duplica ni se modifica.

    python -X utf8 -m postgres

La dirección de la base va en BD_SQL_URL o en postgres/.env.bd (no se sube a git). Sin ella no hace nada.
"""
import json
import logging
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from comun import cli
from comun.dominio.casos import sin_sufijo

from . import conversion as c

LOG = logging.getLogger("postgres")
RAIZ = Path(__file__).resolve().parents[1]
ARCHIVO = Path(__file__).resolve().parent / ".env.bd"
ACCIDENTE = "ACCIDENTE VEHICULAR"


def direccion() -> str:
    if url := os.environ.get("BD_SQL_URL"):
        return url
    if ARCHIVO.exists():
        for linea in ARCHIVO.read_text(encoding="utf-8").splitlines():
            if linea.startswith("BD_SQL_URL="):
                return linea.split("=", 1)[1].strip()
    return ""


# --- lo que ya está en los Excel, según las bases de trabajo de cada módulo --------------------------------------

def casos_de(nombre: str) -> list[dict]:
    """Casos exportados de homicidios, detenciones o protestas, con quién los confirmó."""
    raiz = RAIZ / f"{nombre}-rss"
    base = raiz / cli.configuracion(raiz)["base"]
    if not base.exists():
        return []
    with closing(sqlite3.connect(base, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        return [dict(f) | {"datos": json.loads(f["datos"] or "{}"), "enlace": sin_sufijo(f["enlace"])} for f in db.execute(
            "select c.*, (select revisor from historial h where h.caso=c.id and h.estado='subido' "
            "order by h.id desc limit 1) as revisor from casos c where c.estado='exportado' order by c.id")]


def accidentes() -> list[dict]:
    """Solo accidentes: homicidios y protestas los sube su propio módulo. El histórico del Excel no se vuelve a subir."""
    base = RAIZ / "incidentes" / "incidentes-rss" / "data" / "incidentes.sqlite3"
    if not base.exists():
        return []
    with closing(sqlite3.connect(base, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        return [dict(f) for f in db.execute(
            "select * from incidentes i where exportado=1 and motivo=? and not exists("
            "select 1 from publicaciones p where p.incidente_id=i.id and p.estado='historico')", (ACCIDENTE,))]


# --- escritura ------------------------------------------------------------------------------------------------

def buscar(cur, tabla: str, nombre) -> int | None:
    """El id del catálogo cuyo nombre coincide, sin importar tildes ni mayúsculas."""
    cur.execute(f"select id, nombre from {tabla}")
    return next((i for i, n in cur.fetchall() if c.clave(n) == c.clave(nombre)), None)


def incidente(cur, tipo: str, fila: dict) -> tuple[int, bool]:
    """(id, si es nuevo). Ya está si se subió antes o si alguien registró esa noticia con ese tipo."""
    cur.execute("select id from tipos_incidente where nombre=%s", (tipo,))
    fila["tipo_id"] = cur.fetchone()[0]
    fila["hash_dedupe"] = f"auto:{tipo}:{fila['link']}"
    cur.execute("select id from incidentes where hash_dedupe=%(hash_dedupe)s or "
                "(tipo_id=%(tipo_id)s and lower(rtrim(link,'/'))=lower(rtrim(%(link)s,'/'))) limit 1", fila)
    if hallado := cur.fetchone():
        return hallado[0], False
    fila |= {"estado": "aprobado", "origen": "api", "origen_ref": "automatizacion"}
    columnas = list(fila)
    cur.execute(f"insert into incidentes({','.join(columnas)},validado_en) values("
                f"{','.join(f'%({k})s' for k in columnas)},now()) returning id", fila)
    return cur.fetchone()[0], True


def base_de(caso: dict, distritos) -> dict:
    d = caso["datos"]
    lat, lon = c.coordenadas(d.get("latitud"), d.get("longitud"))
    return dict(fecha=d["fecha"], titulo=caso.get("titulo") or d.get("nombre"), descripcion=caso.get("descripcion"),
                link=caso["enlace"], ubigeo=c.ubigeo(distritos, d.get("provincia"), d.get("distrito")),
                lugar=c.texto(d.get("lugar")), latitud=lat, longitud=lon,
                registrado_por=caso.get("revisor"), validado_por=caso.get("revisor"))


def homicidio(cur, casos: list[dict], distritos) -> bool:
    """Los casos de una misma noticia son un incidente con varias víctimas."""
    primero = casos[0]["datos"]
    id_, nuevo = incidente(cur, "HOMICIDIO", base_de(casos[0], distritos))
    if nuevo:
        cur.execute("insert into homicidios_detalle(incidente_id,hora,franja_horaria,movil_id) values(%s,%s,%s,%s)",
                    (id_, c.hora(primero.get("hora")), c.franja(primero.get("horario")),
                     buscar(cur, "moviles_homicidio", primero.get("movil"))))
    cur.execute("select 1 from homicidios_detalle where incidente_id=%s", (id_,))
    if not cur.fetchone():
        return False
    cur.execute("select count(*) from homicidio_victimas where incidente_id=%s", (id_,))
    faltan = casos[cur.fetchone()[0]:]
    for caso in faltan:
        d = caso["datos"]
        cur.execute("insert into homicidio_victimas(incidente_id,nombres,apellidos,sexo,edad,nacionalidad) "
                    "values(%s,%s,%s,%s,%s,%s)",
                    (id_, c.texto(d.get("nombre")), c.texto(d.get("apellido")), c.sexo(d.get("sexo")),
                     c.entero(d.get("edad"), 120), c.nacionalidad(d.get("nacionalidad"))))
    return nuevo or bool(faltan)


def detencion(cur, casos: list[dict], distritos) -> bool:
    d = casos[0]["datos"]
    id_, nuevo = incidente(cur, "DETENCIÓN", base_de(casos[0], distritos))
    if not nuevo:
        return False
    banda = None
    if nombre := c.texto(d.get("banda")):
        cur.execute("select id from bandas_criminales where lower(nombre)=lower(%s)", (nombre,))
        if not (hallada := cur.fetchone()):
            cur.execute("insert into bandas_criminales(nombre) values(%s) returning id", (nombre,))
            hallada = cur.fetchone()
        banda = hallada[0]
    cur.execute("insert into detenciones_detalle(incidente_id,detenidos,detenidos_hombres,detenidos_mujeres,banda_id,"
                "autoridad,palabras_clave) values(%s,%s,%s,%s,%s,%s,%s)",
                (id_, *c.detenidos(d.get("detenidos"), d.get("hombres"), d.get("mujeres")), banda,
                 c.texto(d.get("autoridad")), c.texto(d.get("palabras"))))
    for delito in {buscar(cur, "delitos", x["datos"].get("delito")) for x in casos} - {None}:
        cur.execute("insert into detencion_delitos values(%s,%s)", (id_, delito))
    return True


def protesta(cur, casos: list[dict], distritos) -> bool:
    d = casos[0]["datos"]
    id_, nuevo = incidente(cur, "PROTESTA", base_de(casos[0], distritos))
    if not nuevo:
        return False
    cur.execute("insert into protestas_detalle(incidente_id,causa_id) values(%s,%s)",
                (id_, buscar(cur, "causas_protesta", d.get("motivo"))))
    cur.execute("select id, dimension::text, opcion from criterios_impacto")
    for criterio, dimension, opcion in cur.fetchall():
        if c.clave(opcion) == c.opcion(d.get(dimension.removeprefix("resultados_"))):
            cur.execute("insert into protesta_evaluacion values(%s,%s,%s)", (id_, dimension, criterio))
    return True


def accidente(cur, fila: dict) -> bool:
    lat, lon = c.coordenadas(fila["latitud"], fila["longitud"])
    codigo = (fila["ubigeo"] or "").ljust(6, "0") if fila["ubigeo"] else None
    cur.execute("select 1 from ubigeos where codigo=%s", (codigo,))
    return incidente(cur, ACCIDENTE, dict(
        fecha=fila["fecha"], titulo=fila["titulo"], link=fila["enlace"], ubigeo=codigo if cur.fetchone() else None,
        lugar=c.texto(json.loads(fila["detalles"] or "{}").get("lugar")), latitud=lat, longitud=lon))[1]


def pendientes() -> list[tuple]:
    """(nombre de la BD, función, lo que recibe): un elemento por hecho."""
    hechos = []
    for nombre, funcion in (("homicidios", homicidio), ("detenciones", detencion), ("protestas", protesta)):
        por_enlace = {}
        for caso in casos_de(nombre):
            por_enlace.setdefault(caso["enlace"], []).append(caso)
        hechos += [(nombre, funcion, casos) for casos in por_enlace.values()]
    return hechos + [("incidentes", accidente, fila) for fila in accidentes()]


def subir(url: str = "") -> dict:
    """{bd: nuevos}. Un hecho que falla se avisa y no detiene a los demás."""
    url = url or direccion()
    hechos = pendientes() if url else []
    if not hechos:
        return {}
    import psycopg

    resultado = {}
    with psycopg.connect(url, connect_timeout=10, autocommit=True) as conexion:
        with conexion.cursor() as cur:
            cur.execute("select codigo, nombre, codigo_padre from ubigeos where codigo like '02%%'")
            distritos = cur.fetchall()
            for nombre, funcion, hecho in hechos:
                try:
                    with conexion.transaction():
                        nuevo = funcion(cur, hecho) if funcion is accidente else funcion(cur, hecho, distritos)
                    resultado[nombre] = resultado.get(nombre, 0) + int(nuevo)
                except Exception:
                    LOG.exception("No se pudo subir un caso de %s", nombre)
                    resultado["errores"] = resultado.get("errores", 0) + 1
    return resultado


def subir_sin_fallar():
    """Para llamar después de llenar el Excel: si la base está apagada, se reintenta en la siguiente lectura."""
    try:
        if hecho := subir():
            LOG.info("PostgreSQL: %s", hecho)
    except Exception as error:
        LOG.warning("No se pudo subir a PostgreSQL (%s); se intentará de nuevo", error)
