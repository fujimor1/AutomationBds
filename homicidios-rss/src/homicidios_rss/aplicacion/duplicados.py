"""Detecta el mismo hecho contado por otra noticia (sin IA): misma víctima, o mismo día y lugar con edad/nombre compatibles."""
import datetime as dt
import re

from ..dominio.extraccion import sin_tildes


def _tokens(nombre):
    return {t for t in re.findall(r"[a-z]{3,}", sin_tildes(nombre or "").lower()) if t not in ("desconocido", "del", "los", "las")}


def mismo_hecho(a, b):
    """a, b: dicts de datos extraídos."""
    try:
        dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
    except (KeyError, ValueError):
        return False
    if dias > 2:
        return False
    ta, tb = _tokens(a.get("nombre_com")), _tokens(b.get("nombre_com"))
    if len(ta & tb) >= 2:
        return True
    if ta and tb:
        return False
    mismo_sitio = a.get("distrito") == b.get("distrito") and a.get("distrito") != "Desconocido"
    ea, eb = a.get("edad"), b.get("edad")
    edad_ok = ea == eb and ea != "Desconocido"
    sexo_ok = "Desconocido" in (a.get("sexo"), b.get("sexo")) or a.get("sexo") == b.get("sexo")
    la, lb = _tokens(a.get("lugar")) - {"asentamiento", "humano", "avenida", "pasaje"}, _tokens(b.get("lugar")) - {"asentamiento", "humano", "avenida", "pasaje"}
    mismo_lugar = len(la & lb) >= 1
    edad_compat = edad_ok or ("Desconocido" in (ea, eb) and mismo_lugar)
    return dias <= 1 and mismo_sitio and sexo_ok and edad_compat and (edad_ok or mismo_lugar)


def nombre_incompleto(a, b) -> bool:
    return bool(_tokens(a)) and _tokens(a) < _tokens(b)


def mismo_nombre(a, b) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    return ta <= tb or tb <= ta


def posible_repetida(a, b) -> bool:
    """Hasta dos días de diferencia y nada se contradice, pero falta el nombre, la edad o el lugar para asegurarlo."""
    try:
        dias = abs((dt.date.fromisoformat(a["fecha"]) - dt.date.fromisoformat(b["fecha"])).days)
    except (KeyError, ValueError):
        return False
    ta, tb = _tokens(a.get("nombre_com")), _tokens(b.get("nombre_com"))
    if dias > 2 or (ta and tb and not (ta <= tb or tb <= ta)):   # "Luis" y "Luis Paz" sí podrían ser la misma persona
        return False

    def visto(d, campo):
        valor = sin_tildes(str(d.get(campo) or "")).strip().lower()
        return None if valor in ("", "desconocido", "pendiente") else valor
    pares = {k: (visto(a, k), visto(b, k)) for k in ("sexo", "edad", "provincia", "distrito")}
    if any(None not in par and par[0] != par[1] for par in pares.values()):
        return False
    # Hace falta algo en común además de la fecha: el distrito, la edad o parte del nombre.
    return bool(ta and tb) or any(None not in pares[k] for k in ("distrito", "edad"))


CAMPOS = ["nombre_com", "sexo", "edad", "nacionalidad", "hora", "lugar", "movil", "distrito"]


def _norm(v):
    return " ".join(_tokens(str(v))) or str(v).strip().lower()


def fusionar(principal, duplicado, enlace_dup):
    """Completa 'principal' con lo que sepa el duplicado y anota los conflictos. Devuelve la lista de cambios."""
    from ..dominio.extraccion import grupo_etario, horario
    cambios, d = [], principal
    d.setdefault("fuentes", []).append(enlace_dup)
    d.setdefault("conflictos", [])
    for campo in CAMPOS:
        a, b = d.get(campo, "Desconocido"), duplicado.get(campo, "Desconocido")
        if b in ("Desconocido", None, ""):
            continue
        if a in ("Desconocido", None, ""):
            d[campo] = b
            cambios.append(f"{campo}: completado con '{b}'")
            if campo == "nombre_com":
                for k in ("nombre", "apellido"):
                    d[k] = duplicado.get(k, "Desconocido")
            if campo == "edad":
                d["grupo_etario"] = grupo_etario(b)
            if campo == "hora":
                d["hora_fuente"] = duplicado.get("hora_fuente", "") + " (de otra noticia)"
                d["horario"] = duplicado.get("horario", d.get("horario"))
        elif campo not in ("lugar", "distrito") and _norm(a) != _norm(b):
            if campo == "movil" and "Desconocido" not in (a, b):
                pass
            d["conflictos"].append(f"{campo}: '{a}' vs '{b}' ({enlace_dup})")
    if d.get("precision_coordenadas") == "distrito" and duplicado.get("precision_coordenadas") == "lugar":
        d["latitud"], d["longitud"], d["precision_coordenadas"] = duplicado["latitud"], duplicado["longitud"], "lugar"
        cambios.append("coordenadas: más precisas (lugar exacto)")
    if d.get("horario") in (None, "Desconocido") and duplicado.get("horario") not in (None, "Desconocido"):
        d["horario"] = duplicado["horario"]
    return cambios
