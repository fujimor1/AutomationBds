"""¿Dos noticias cuentan la misma protesta?"""
import datetime as dt

from comun.dominio.repetidas import coinciden

from .lugares import clave
from .motivos import PENDIENTE

DIAS_MISMA = 7   # una medida que sigue varios días se registra una vez, el primer día


def mismo_hecho(a, b):
    """Mismo distrito y casi las mismas palabras, hasta una semana después del primer día."""
    try:
        dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
    except (KeyError, ValueError):
        return False
    da, db = clave(str(a.get("distrito"))), clave(str(b.get("distrito")))
    if dias > DIAS_MISMA:
        return False
    pa, pb = set(a.get("palabras") or ()), set(b.get("palabras") or ())
    menor = min(len(pa), len(pb))
    comunes = len(pa & pb)
    if da != db and clave(PENDIENTE) not in (da, db):   # otro distrito: solo si es casi la misma nota
        return dias <= 2 and comunes >= 8 and comunes / menor >= .7
    # El mismo grupo en la misma sede, con un día de diferencia: "paro" en un medio y "plantón" en otro.
    if dias <= 1 and comunes >= 3 and a.get("ente") and a.get("ente") == b.get("ente") \
            and a.get("lugar") == b.get("lugar") and clave(str(a.get("lugar"))) not in (da, clave(PENDIENTE)) \
            and not str(a.get("lugar")).startswith("Calles de"):
        return True
    return menor >= 3 and comunes >= 3 and comunes / menor >= (.4 if dias <= 2 else .5)


def posible_repetida(a, b) -> bool:
    """El mismo día, y coincide lo que ambas dicen del grupo, el tipo y el distrito."""
    def visto(d):
        return (d["ente"] if d.get("ente") not in (None, "", "Ciudadanos") else None,   # "Ciudadanos": no lo dice
                d.get("tipo") if "tipo" not in d.get("faltan", ()) else None,
                clave(str(d["distrito"])) if d.get("distrito") not in (None, "", PENDIENTE) else None)
    return a.get("fecha") == b.get("fecha") and coinciden(*zip(visto(a), visto(b)))
