"""El texto completo de la noticia, cuando el medio lo permite."""
import logging

from comun import pagina_web

LOG = logging.getLogger(__name__)
MAXIMO = 4000


class PaginaOriginal:
    def __init__(self, *, sin_internet=False):
        self.sin_internet = sin_internet

    def texto(self, enlace: str) -> str:
        if self.sin_internet or pagina_web.es_red_social(enlace):
            return ""
        try:
            return pagina_web.descargar(enlace).texto[:MAXIMO]
        except Exception as error:   # se sigue con lo que trae el RSS
            LOG.info("No se pudo leer la página original %s: %s", enlace, error)
            return ""
