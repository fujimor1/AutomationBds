"""¿Dos noticias cuentan la misma detención?"""
import datetime as dt

from comun.dominio.repetidas import coinciden

from .delitos import PENDIENTE
from comun.dominio.lugares import clave


def mismo_hecho(a, b):
    """Mismo delito, distrito y número de detenidos con un día de diferencia como mucho."""
    try:
        dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
    except (KeyError, ValueError):
        return False
    return (dias <= 1 and a.get("delito") == b.get("delito") != PENDIENTE
            and clave(str(a.get("distrito"))) == clave(str(b.get("distrito"))) != clave(PENDIENTE)
            and str(a.get("detenidos")) == str(b.get("detenidos")))


def posible_repetida(a, b) -> bool:
    """Hasta un día de diferencia, y coincide lo que ambas dicen del delito, el distrito y los detenidos."""
    def visto(d):
        return [None if d.get(k) in (None, "", PENDIENTE) else clave(str(d[k])) for k in ("delito", "distrito", "detenidos")]
    try:
        dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
    except (KeyError, ValueError):
        return False
    return dias <= 1 and coinciden(*zip(visto(a), visto(b)))
