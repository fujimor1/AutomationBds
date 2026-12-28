"""De los datos de un caso a los valores que acepta el esquema. Sin conexión: solo reglas."""
import datetime as dt
import unicodedata

VACIOS = {"", "pendiente", "desconocido", "desconocida", "no identificado", "no identificada", "nn", "none"}
NACIONALIDADES = {"peru": "PE", "venez": "VE", "colom": "CO", "ecuat": "EC", "bolivi": "BO", "chile": "CL", "argent": "AR",
                  "brasil": "BR", "china": "CN", "chino": "CN"}
FRANJAS = {"madrugada": "madrugada", "manana": "manana", "tarde": "tarde", "noche": "noche"}

# Opciones de protestas que en el catálogo se escriben distinto (mismos puntos).
OPCIONES = {"ongs, sindicatos": "ONG / SINDICATO / FRENTE DE DEFENSA", "mes": "MES O MÁS", "100-1000": "DE 100 A 1000",
            "mas de 10000": "MÁS DE 1000"}


def clave(texto) -> str:
    plano = unicodedata.normalize("NFD", str(texto or "").casefold())
    return " ".join("".join(c for c in plano if unicodedata.category(c) != "Mn").split())


def opcion(valor) -> str:
    """La opción como la escribe el catálogo de la base, ya lista para comparar."""
    return clave(OPCIONES.get(clave(valor), valor))


def texto(valor) -> str | None:
    return None if clave(valor) in VACIOS else str(valor).strip()


def entero(valor, maximo: int = 30000) -> int | None:
    try:
        n = int(str(valor).strip())
    except ValueError:
        return None
    return n if 0 <= n <= maximo else None


def hora(valor) -> dt.time | None:
    try:
        return dt.datetime.strptime(str(valor), "%H:%M").time()
    except ValueError:
        return None


def sexo(valor) -> str | None:
    return {"m": "M", "masculino": "M", "f": "F", "femenino": "F"}.get(clave(valor))


def nacionalidad(valor) -> str | None:
    return next((iso for inicio, iso in NACIONALIDADES.items() if clave(valor).startswith(inicio)), None)


def franja(valor) -> str | None:
    return FRANJAS.get(clave(valor))


def coordenadas(latitud, longitud) -> tuple[float | None, float | None]:
    """Las dos o ninguna, y dentro del Perú, como exige el esquema."""
    try:
        lat, lon = float(latitud), float(longitud)
    except (TypeError, ValueError):
        return None, None
    return (lat, lon) if -18.6 <= lat <= 0.1 and -81.5 <= lon <= -68.5 else (None, None)


def detenidos(total, hombres, mujeres) -> tuple[int | None, int | None, int | None]:
    total, hombres, mujeres = entero(total), entero(hombres), entero(mujeres)
    if total is not None and total < (hombres or 0) + (mujeres or 0):
        hombres = mujeres = None
    return total, hombres, mujeres


def ubigeo(distritos: list[tuple[str, str, str | None]], provincia, distrito) -> str:
    """distritos: (codigo, nombre, codigo_padre). Lo más preciso que se conozca, dentro de Áncash."""
    codigo = "020000"
    for nombre in (provincia, distrito):
        hallado = next((c for c, n, padre in distritos if padre == codigo and clave(n) == clave(nombre)), None)
        if not hallado:
            break
        codigo = hallado
    return codigo
