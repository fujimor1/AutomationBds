import asyncio
import hashlib
import hmac
import logging
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from math import ceil
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates
from starlette.datastructures import FormData

from .modulos import Modulo

LOG = logging.getLogger(__name__)
LIMA = timezone(timedelta(hours=-5))
DIRECTORIO = Path(__file__).resolve().parent
PLANTILLAS = Jinja2Templates(directory=[DIRECTORIO / "plantillas", *(
    DIRECTORIO / "features" / nombre / "plantillas" for nombre in ("bandeja", "revision", "agente", "estado", "descargas")
)])
TAMANO = 15
POR_ACLARAR = "por_aclarar"
ESTADOS = {
    "pendiente": ("Pendiente", "time", "ambar"),
    "requiere_correccion": ("En corrección", "error-warning", "violeta"),
    "aprobado": ("Aprobado", "checkbox-circle", "verde"),
    "subido": ("Exportado", "file-excel-2", "cian"),
    "descartado": ("Descartado", "close", "neutro"),
}
CAMPOS = {
    "motivo": "Tipo de incidente", "titulo": "Título", "fecha": "Fecha del hecho",
    "departamento": "Departamento", "provincia": "Provincia", "distrito": "Distrito",
    "lugar": "Lugar exacto", "ruta_km": "Ruta y kilometraje", "referencia": "Referencia",
    "coordenadas": "Coordenadas",
}
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
PRECISIONES = {"exacta": "Exacta", "referencia": "De referencia", "administrativa": "Administrativa"}


def fecha_breve(valor: str | date) -> str:
    try:
        marca = date.fromisoformat(valor) if isinstance(valor, str) else valor
    except ValueError:
        return valor or "PENDIENTE"
    return f"{marca.day:02d} {MESES[marca.month - 1]} {marca.year}"


def fecha_hora(valor: str) -> str:
    marca = datetime.fromisoformat(valor).astimezone(LIMA)
    return f"{fecha_breve(marca.date())} · {marca:%H:%M}"


def enlace_externo(valor: str) -> str:
    try:
        url = urlsplit(valor)
        return valor if url.scheme in ("http", "https") and url.hostname else ""
    except ValueError:
        return ""


def presentar_valor(valor) -> str:
    if valor is None or valor == "":
        return "PENDIENTE"
    if isinstance(valor, dict):
        return f"{valor['latitud']:.6f}, {valor['longitud']:.6f}"
    return str(valor)


INCIDENTES = Modulo("incidentes", "Incidentes", "incidente", hecho="accidente", no_es="No es accidente vehicular",
                    descripcion="Revisa los accidentes vehiculares, homicidios y protestas")


def render(request: Request, nombre: str, *, seccion: str, status: int = 200, **datos):
    modulo = datos.get("modulo", INCIDENTES)

    def ruta(nombre: str, **valores) -> str:
        """La página 'nombre' del módulo que se está viendo."""
        if modulo is not INCIDENTES:
            nombre, valores = f"casos:{nombre}", {"modulo": modulo.clave, **valores}
        return request.url_for(nombre, **valores).path

    contexto = {
        "ruta": ruta,
        "modulos": (INCIDENTES, *request.app.state.modulos.values()), "modulo": INCIDENTES,
        "seccion": seccion, "estados": ESTADOS, "etiquetas_campos": CAMPOS,
        "fecha_actual": fecha_breve(datetime.now(LIMA).date()),
        "revisor_web": request.app.state.revisor, "csrf": token_csrf(request),
        # Con el clasificador propio no hay agente: se ocultan sus accesos.
        "con_agente": modulo is INCIDENTES and request.app.state.config is not None and request.app.state.config.modelo != "local",
        **datos,
    }
    respuesta = PLANTILLAS.TemplateResponse(request=request, name=nombre, context=contexto, status_code=status)
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


def token_csrf(request: Request) -> str:
    return hmac.new(request.app.state.clave_csrf, b"revision-web", hashlib.sha256).hexdigest()


async def formulario(request: Request) -> FormData:
    datos = await request.form(max_fields=30)
    token = datos.get("csrf", "")
    if not isinstance(token, str) or not hmac.compare_digest(token_csrf(request).encode("ascii"), token.encode("utf-8")):
        raise HTTPException(403, "La sesión cambió. Recarga la página y vuelve a intentarlo.")
    return datos


def texto(datos: FormData, clave: str) -> str:
    valor = datos.get(clave, "")
    return valor.strip() if isinstance(valor, str) else ""


def revisor(request: Request, datos: FormData) -> str:
    nombre = request.app.state.revisor or texto(datos, "revisor")
    if not nombre or len(nombre) > 100:
        raise ValueError("Indica un nombre de revisor de hasta 100 caracteres.")
    return nombre


def configuracion(request: Request):
    """La de Incidentes. Sin ella sus páginas responden con el motivo y las demás BD siguen."""
    if request.app.state.config is None:
        raise HTTPException(503, f"Incidentes no está disponible. {request.app.state.error_incidentes}")
    return request.app.state.config


def es_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true" and request.headers.get("HX-History-Restore-Request") != "true"


def paginacion(pagina: int, total: int, tamano: int) -> dict:
    ultima = max(1, ceil(total / tamano))
    return {"pagina": pagina, "ultima": ultima, "inicio": (pagina - 1) * tamano + 1 if total else 0,
            "fin": min(pagina * tamano, total), "total": total}


async def eventos_bandeja(base):
    with closing(sqlite3.connect(base, timeout=.2)) as db:
        anterior = None
        reloj = asyncio.get_running_loop().time
        ultimo_envio = reloj()
        while True:
            version, = db.execute("PRAGMA data_version").fetchone()
            if version != anterior:
                anterior = version
                ultimo_envio = reloj()
                yield "event: bandeja\ndata: actualizada\n\n"
            elif reloj() - ultimo_envio >= 15:
                ultimo_envio = reloj()
                yield ": conectado\n\n"
            await asyncio.sleep(.75)


def correccion_formulario(campo: str, datos: FormData, obligatorios) -> dict:
    motivo = texto(datos, "motivo")
    if motivo == "otro":
        motivo = texto(datos, "otro_motivo")
    cambio = {"motivo": motivo, "enlace": texto(datos, "enlace"), "evidencia": texto(datos, "evidencia")}
    modo = texto(datos, "modo")
    if modo == "revisar":
        return cambio
    if modo == "vacio" and campo not in obligatorios:
        return cambio | {"valor": None}
    if modo != "valor":
        raise ValueError("Selecciona cómo resolver el campo.")
    if campo == "coordenadas":
        try:
            latitud, longitud = (float(texto(datos, nombre).replace(",", ".")) for nombre in ("latitud", "longitud"))
        except ValueError as error:
            raise ValueError("Indica una latitud y longitud válidas.") from error
        valor = {"latitud": latitud, "longitud": longitud,
                 "fuente": texto(datos, "fuente_coordenadas"), "precision": texto(datos, "precision")}
    else:
        valor = texto(datos, "valor")
    return cambio | {"valor": valor}


PLANTILLAS.env.filters.update(fecha_breve=fecha_breve, fecha_hora=fecha_hora,
                              enlace_externo=enlace_externo, valor_revision=presentar_valor)
PLANTILLAS.env.globals.update(precisiones=PRECISIONES)
