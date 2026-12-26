import base64
import binascii
import hmac
import ipaddress
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse

from incidentes_rss.infraestructura.configuracion import Configuracion
from incidentes_rss.infraestructura.geografia import CatalogoUbigeo
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite
from . import INCIDENTES, modulos
from .compartido import DIRECTORIO, render
from .router import router


def es_local(request: Request) -> bool:
    if request.client is None:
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


def crear_app(ruta: Path | None = None, otras_bd: dict | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(panel):
        config = Configuracion.cargar(ruta or Path(os.getenv("INCIDENTES_CONFIG") or INCIDENTES / "config" / "automatizacion.toml"))
        catalogo = CatalogoUbigeo(config.ubigeo)
        catalogo.validar_zonas(config.zonas)
        config.base.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(config.base)) as conexion:
            RepositorioSQLite(conexion)
        panel.state.config = config
        panel.state.catalogo = catalogo
        panel.state.modulos = modulos.cargar() if otras_bd is None else otras_bd
        yield

    panel = FastAPI(title="ABD", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    usuario, clave = (os.getenv(variable, "") for variable in ("INCIDENTES_WEB_USUARIO", "INCIDENTES_WEB_CLAVE"))
    if bool(usuario) != bool(clave) or ":" in usuario:
        raise ValueError("Configura un usuario y una contraseña válidos para el panel web.")
    panel.state.revisor = usuario
    panel.state.clave_csrf = clave.encode("utf-8") if clave else secrets.token_bytes(32)

    @panel.middleware("http")
    async def acceso(request, siguiente):
        if usuario and not identidad_valida(request, usuario, clave):
            return PlainTextResponse("Ingresa con tu cuenta del panel.", 401,
                                     headers={"WWW-Authenticate": 'Basic realm="ABD", charset="UTF-8"'})
        if not usuario and not es_local(request):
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

    panel.mount("/estatico", StaticFiles(directory=DIRECTORIO / "estatico"), name="estatico")
    panel.include_router(router)
    return panel


app = crear_app()
