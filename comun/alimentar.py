"""Las fuentes vinculadas completan los datos que le faltan al caso.

Solo se llena lo que falta (o lo que otra fuente precisa mejor); lo que corrigió una persona no se toca, y si dos fuentes
se contradicen no se cambia nada: se avisa. En datos["de_fuentes"] queda de qué noticia salió cada dato y qué había antes.

Del adaptador, todo opcional: bloques {campo: campos que se toman juntos}, contrastar (campos), y las funciones
falta(datos, campo), mejora(campo, datos, otro), distinto(campo, a, b) y tras_alimentar(datos, tomados, devueltos).
"""
import re
import unicodedata

COORDENADAS = "coordenadas"
PUNTO = ("latitud", "longitud", "origen", "precision_coordenadas")
APROXIMADO = r"centro|distrito|provincia|unidad|habitual"


def clave(valor) -> str:
    plano = unicodedata.normalize("NFD", str(valor)).encode("ascii", "ignore").decode()
    return " ".join(plano.lower().split())


def vacio(valor) -> bool:
    return valor is None or clave(valor) in ("", "pendiente", "desconocido")


def precision(datos) -> int:
    if datos.get("latitud") is None or datos.get("longitud") is None:
        return 0
    origen = datos.get("precision_coordenadas") or datos.get("origen") or ""
    return 1 if re.search(APROXIMADO, origen) and origen != "mismo lugar en la BD" else 2


class _Reglas:
    def __init__(self, adaptador):
        self.bloques = getattr(adaptador, "bloques", {})
        self.contrastar = getattr(adaptador, "contrastar", ())
        self.falta = getattr(adaptador, "falta", lambda d, c: vacio(d.get(c)))
        self.mejora = getattr(adaptador, "mejora", lambda c, d, o: False)
        self.distinto = getattr(adaptador, "distinto", lambda c, a, b: clave(a) != clave(b))
        self.tras = getattr(adaptador, "tras_alimentar", lambda d, t, q: None)


def _compatible(a, b, campo) -> bool:
    return vacio(a.get(campo)) or vacio(b.get(campo)) or clave(a[campo]) == clave(b[campo])


def _tomables(r, datos, otro):
    """(dato, campos que van juntos) que la otra fuente puede aportar. Se evalúa uno a uno porque cada uno influye en el siguiente."""
    for campo, juntos in r.bloques.items():
        if not r.falta(otro, campo) and (r.falta(datos, campo) or r.mejora(campo, datos, otro)):
            yield campo, juntos
    if _compatible(datos, otro, "provincia"):
        if vacio(datos.get("distrito")) and not vacio(otro.get("distrito")):
            yield "distrito", ("provincia", "distrito")
        elif vacio(datos.get("provincia")) and not vacio(otro.get("provincia")):
            yield "provincia", ("provincia",)
        if _compatible(datos, otro, "distrito"):
            if not vacio(otro.get("lugar")) and (vacio(datos.get("lugar")) or r.mejora("lugar", datos, otro)):
                yield "lugar", ("lugar",)
            # El punto solo sirve si es del mismo distrito y del mismo lugar que quedaron en el caso.
            if (precision(otro) > precision(datos) and not vacio(otro.get("provincia"))
                    and all(clave(datos.get(k)) == clave(otro.get(k)) for k in ("provincia", "distrito", "lugar"))):
                yield COORDENADAS, PUNTO


def _tocado(campo, juntos, tocados) -> bool:
    return bool(tocados & {campo, *juntos})


def alimentar(adaptador, datos: dict, fuentes, tocados=frozenset()) -> bool:
    """fuentes: (enlace, medio, datos) de la más antigua a la más nueva. Modifica 'datos'; dice si cambió algo."""
    r, de_fuentes, tomados = _Reglas(adaptador), dict(datos.get("de_fuentes") or {}), set()
    for enlace, medio, otro in fuentes:
        for campo, juntos in _tomables(r, datos, otro):
            if _tocado(campo, juntos, tocados):
                continue
            presentes = [k for k in juntos if k in otro or k in datos]
            antes = {k: datos.get(k) for k in presentes}
            datos.update({k: otro.get(k) for k in presentes})
            # Si esa noticia ya lo había tomado de otra, el dato es de la otra.
            origen = (otro.get("de_fuentes") or {}).get(campo) or dict(enlace=enlace, fuente=medio)
            de_fuentes[campo] = dict(enlace=origen["enlace"], fuente=origen["fuente"],
                                     antes=de_fuentes.get(campo, {}).get("antes", antes))
            tomados.add(campo)
            r.tras(datos, {campo}, set())
    if tomados:
        datos["de_fuentes"] = de_fuentes
    return bool(tomados)


def devolver(adaptador, datos: dict, enlaces, tocados=frozenset()) -> None:
    """Quita lo que se tomó de una noticia que resultó ser de otro hecho."""
    de_fuentes, devueltos = dict(datos.get("de_fuentes") or {}), set()
    for campo, dato in list(de_fuentes.items()):
        if dato["enlace"] in enlaces:
            if not _tocado(campo, dato["antes"], tocados):
                datos.update(dato["antes"])
                devueltos.add(campo)
            del de_fuentes[campo]
    datos["de_fuentes"] = de_fuentes
    _Reglas(adaptador).tras(datos, set(), devueltos)


def contrastes(adaptador, datos: dict, fuentes, tocados=frozenset()) -> dict[str, str]:
    """Campos en que otra fuente dice algo distinto, para que una persona elija."""
    r, avisos = _Reglas(adaptador), {}
    for campo in r.contrastar:
        if campo in tocados or r.falta(datos, campo):
            continue
        otros = {}
        for _, medio, otro in fuentes:
            if not r.falta(otro, campo) and r.distinto(campo, datos[campo], otro[campo]):
                otros.setdefault(str(otro[campo]), medio)
        if otros:
            avisos[campo] = "Otra fuente dice " + "; ".join(f"{v} · {medio}" for v, medio in otros.items())
    return avisos
