import base64
import binascii
import hmac
import ipaddress
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse

from . import INCIDENTES, modulos, router
from .compartido import DIRECTORIO, render

LOG = logging.getLogger(__name__)


def es_local(request: Request) -> bool:
    if request.client is None or os.getenv("EN_SERVIDOR"):   # tras un proxy, "local" no significa nada
        return False
    try:
        origen = ipaddress.ip_address(request.client.host)
        host = request.url.hostname or ""
        return origen.is_loopback and (host == "localhost" or ipaddress.ip_address(host).is_loopback)
    except ValueError:
        return False


def identidad_valida(request: Request, usuario: str, clave: str) -> bool:
    esquema, _, credenciales = request.headers.get("Authorization", "").partition(" ")
    if esquema.lower() != "basic":
        return False
    try:
        identidad = base64.b64decode(credenciales, validate=True)
    except (ValueError, binascii.Error):
        return False
    return hmac.compare_digest(identidad, f"{usuario}:{clave}".encode("utf-8"))


def cargar_incidentes(estado, ruta: Path) -> None:
    """Deja en 'estado' su configuración y su catálogo, o por qué no se pudo."""
    estado.config = estado.catalogo = None
    if estado.error_incidentes:
        return
    try:
        from . import incidentes

        estado.config, estado.catalogo = incidentes.cargar(ruta)
    except Exception as error:
        LOG.exception("Incidentes no carga; las demás BD siguen")
        estado.error_incidentes = f"{type(error).__name__}: {error}"


def crear_app(ruta: Path | None = None, otras_bd: dict | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(panel):
        cargar_incidentes(panel.state, ruta or Path(os.getenv("INCIDENTES_CONFIG") or INCIDENTES / "config" / "automatizacion.toml"))
        panel.state.modulos = modulos.cargar() if otras_bd is None else otras_bd
        yield

    panel = FastAPI(title="ABD", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    usuario, clave = (os.getenv(variable, "") for variable in ("INCIDENTES_WEB_USUARIO", "INCIDENTES_WEB_CLAVE"))
    if bool(usuario) != bool(clave) or ":" in usuario:
        raise ValueError("Configura un usuario y una contraseña válidos para el panel web.")
    # A propósito y solo para pruebas: cualquiera con la dirección ve y cambia todo.
    abierto = os.getenv("PANEL_ABIERTO") == "1"
    panel.state.revisor = usuario
    panel.state.clave_csrf = clave.encode("utf-8") if clave else secrets.token_bytes(32)

    @panel.middleware("http")
    async def acceso(request, siguiente):
        if usuario and not identidad_valida(request, usuario, clave):
            return PlainTextResponse("Ingresa con tu cuenta del panel.", 401,
                                     headers={"WWW-Authenticate": 'Basic realm="ABD", charset="UTF-8"'})
        if not usuario and not abierto and not es_local(request):
            return PlainTextResponse("El acceso remoto requiere configurar las credenciales del panel.", 403)
        respuesta = await siguiente(request)
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["Referrer-Policy"] = "same-origin"
        respuesta.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )
        return respuesta

    @panel.exception_handler(HTTPException)
    async def error_http(request, error):
        return render(request, "error.html", seccion="", status=error.status_code, mensaje=error.detail)

    @panel.exception_handler(sqlite3.Error)
    async def error_base(request, error):
        LOG.error("No se pudo usar una base en %s", request.url.path, exc_info=error)
        return render(request, "error.html", seccion="", status=503,
                      mensaje="No se pudo leer la base de esta página. Puede estar en uso o dañada; las demás siguen disponibles.")

    panel.mount("/estatico", StaticFiles(directory=DIRECTORIO / "estatico"), name="estatico")
    rutas, panel.state.error_incidentes = router.crear()
    panel.include_router(rutas)
    return panel


app = crear_app()
