"""Las BD que muestra el front. Todas usan las plantillas de incidentes; aquí está lo que cambia: nombres y textos."""
import importlib
import logging
from dataclasses import dataclass
from functools import cached_property

from . import RAIZ

LOG = logging.getLogger(__name__)
ICONOS = {"incidentes": "route", "homicidios": "fingerprint", "detenciones": "shield-check", "protestas": "newspaper"}


@dataclass
class Modulo:
    clave: str
    nombre: str
    singular: str = "caso"
    femenino: bool = False
    descripcion: str = "Revisa los casos"
    hecho: str = ""       # cómo se llama el hecho, si no es el singular
    no_es: str = ""
    auto: object = None   # comun.servicio.Automatizacion
    error: str = ""

    def __post_init__(self):
        a = self.femenino
        self.plural = self.nombre.lower()
        self.hecho = self.hecho or self.singular
        self.un, self.el, self.los, self.del_, self.al, self.este, self.otro = (
            ("una", "la", "las", "de la", "a la", "esta", "otra") if a
            else ("un", "el", "los", "del", "al", "este", "otro"))
        for palabra in ("nuevo", "aprobado", "aprobados", "elegido", "descartado"):
            setattr(self, palabra, palabra.replace("ado", "ada").replace("ido", "ida").replace("evo", "eva") if a else palabra)
        self.no_es = self.no_es or f"No es {self.un} {self.hecho}"

    @property
    def icono(self):
        return ICONOS.get(self.clave, "database-2")

    @property
    def ruta(self):
        return "/" if self.clave == "incidentes" else f"/{self.clave}"

    @cached_property
    def revision(self):
        from comun.revision import Revision

        return Revision(self.auto)


# clave -> (clase del adaptador, textos)
ADAPTADORES = {
    "homicidios": ("Homicidios", dict(singular="homicidio", descripcion="Revisa los homicidios")),
    "detenciones": ("Detenciones", dict(singular="detención", femenino=True, descripcion="Revisa las detenciones")),
    "protestas": ("Protestas", dict(singular="protesta", femenino=True, descripcion="Revisa las protestas")),
}


def cargar() -> dict[str, Modulo]:
    """Un módulo que no carga (falta la carpeta o una librería) se muestra con su aviso y no detiene a los demás."""
    modulos = {}
    for clave, (clase, textos) in ADAPTADORES.items():
        modulo = modulos[clave] = Modulo(clave, clave.capitalize(), **textos)
        raiz = RAIZ / f"{clave}-rss"
        try:
            from comun import cli
            from comun.servicio import Automatizacion

            cfg = cli.configuracion(raiz)
            adaptador = getattr(importlib.import_module(f"{clave}_rss.adaptador"), clase)(raiz, cfg)
            modulo.auto = Automatizacion(raiz, cfg, adaptador)
        except Exception as error:
            LOG.exception("No se pudo cargar %s", clave)
            modulo.error = f"{type(error).__name__}: {error}"
    return modulos
