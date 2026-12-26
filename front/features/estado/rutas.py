"""Una página con la última consulta de cada BD, lo que falló y lo que espera un reintento."""
import logging
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.datastructures import FormData
from starlette.responses import RedirectResponse

from ...compartido import INCIDENTES, formulario, render, texto

LOG = logging.getLogger(__name__)
router = APIRouter()
CLASES = {"temporal": "Temporal", "configuracion": "Configuración", "datos": "Datos", "inesperado": "Inesperado"}
VEREDICTOS = {   # clave: (texto, color)
    "bien": ("Funcionando", "verde"), "consultando": ("Consultando", "cian"), "con_fallos": ("Con fallos", "ambar"),
    "fallido": ("No pudo consultar", "violeta"), "detenido": ("Búsqueda apagada", "neutro"),
    "sin_uso": ("Nunca ha buscado", "neutro"), "no_carga": ("No disponible", "violeta"),
}


def veredicto(s: dict, ahora: datetime) -> str:
    ultimo = s["ultimo"]
    if not ultimo:
        return "sin_uso"
    # Una consulta puede tardar: se da por apagada tras tres esperas sin noticias, y nunca antes de 20 minutos.
    marca = datetime.fromisoformat(ultimo.get("fin") or ultimo["inicio"])
    if (ahora - marca).total_seconds() > max(20, 3 * s["espera"]) * 60:
        return "detenido"
    return {"completo": "bien", "en_curso": "consultando", "fallido": "fallido"}.get(ultimo["estado"], "con_fallos")


def leer(modulo, consultar) -> dict:
    """La situación de una BD. Si no se puede leer, se dice por qué y las demás se muestran igual."""
    try:
        s = consultar()
        clave = veredicto(s, datetime.now(timezone.utc))
        return dict(modulo=modulo, error="", veredicto=VEREDICTOS[clave], **s)
    except Exception as error:
        LOG.exception("No se pudo leer el estado de %s", modulo.nombre)
        return no_carga(modulo, f"{type(error).__name__}: {error}")


def no_carga(modulo, error) -> dict:
    return dict(modulo=modulo, error=error, veredicto=VEREDICTOS["no_carga"], ultimo=None, correcto="", pendientes=0,
                fallidas=0, con_fallo=[])


def de_incidentes(estado) -> dict:
    if estado.config is None:
        return no_carga(INCIDENTES, estado.error_incidentes)
    from ...incidentes import situacion

    return leer(INCIDENTES, lambda: situacion(estado.config))


@router.get("/estado", name="estado")
def ver_estado(request: Request, aviso: str = ""):
    estado = request.app.state
    filas = [de_incidentes(estado)] + [
        leer(m, m.auto.situacion) if m.auto is not None else no_carga(m, m.error) for m in estado.modulos.values()]
    return render(request, "estado.html", seccion="estado", filas=filas, clases=CLASES,
                  aviso="La noticia vuelve a la cola. Se procesa en la siguiente consulta." if aviso == "reintento" else "")


@router.post("/estado/{modulo}/reintentar", name="reintentar_noticia")
def reintentar(request: Request, modulo: str, datos: Annotated[FormData, Depends(formulario)]):
    elegido = request.app.state.modulos.get(modulo)
    if elegido is None or elegido.auto is None:
        raise HTTPException(404, "La página no existe.")
    elegido.auto.reintentar("fallida", texto(datos, "enlace") or None)
    return RedirectResponse("/estado?aviso=reintento", status_code=303)
