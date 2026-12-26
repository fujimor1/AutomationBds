"""Lo que una persona puede corregir, lo que se exige para aprobar y los casos que salen de otro."""
import datetime as dt

from ..dominio.extraccion import DESC

# (clave, etiqueta, opciones)
CAMPOS = [(k, t, o) for k, t, o in (
    ("fecha", "Fecha (AAAA-MM-DD)", None), ("hora", "Hora (HH:MM)", None), ("horario", "Horario", None),
    ("nombre_com", "Nombre completo", None), ("nombre", "Nombre", None), ("apellido", "Apellido", None),
    ("sexo", "Sexo (M/F)", None), ("edad", "Edad", None), ("grupo_etario", "Grupo etario", None),
    ("nacionalidad", "Nacionalidad", None), ("provincia", "Provincia", None), ("distrito", "Distrito", None),
    ("lugar", "Lugar", None), ("movil", "Móvil", None), ("latitud", "Latitud", None), ("longitud", "Longitud", None))]


def corregir(datos, forma):
    for k, _, _ in CAMPOS:
        if k not in forma:
            continue
        v = str(forma[k] if forma[k] is not None else "").strip()
        if k in ("latitud", "longitud"):
            datos[k] = float(v) if v not in ("", "None") else None
        elif k == "edad" and v.isdigit():
            datos[k] = int(v)
        else:
            datos[k] = v or DESC


def validar(datos) -> str:
    try:
        dt.date.fromisoformat(datos.get("fecha", ""))
        if datos.get("hora") not in (None, DESC):
            dt.datetime.strptime(datos["hora"], "%H:%M")
    except ValueError:
        return "Revisa la fecha (AAAA-MM-DD) y la hora (HH:MM o Desconocido)"
    return ""


def otra_victima(datos) -> dict:
    """Mismo hecho, otra persona: se conservan la fecha, la hora y el lugar."""
    datos.update({k: DESC for k in ("nombre_com", "nombre", "apellido", "sexo", "edad", "grupo_etario", "nacionalidad")})
    datos.pop("de_fuentes", None)
    return datos


def para_incidentes(datos, titulo) -> dict:
    """En Incidentes el título de un homicidio es el nombre de la víctima, si se sabe."""
    nombre = datos.get("nombre_com") or DESC
    return dict(titulo=titulo if nombre == DESC else nombre, persona=nombre)
