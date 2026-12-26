"""Conecta las piezas de detenciones con el flujo común (comun/aplicacion/servicio.py). Aquí no van reglas:
dominio/ tiene las reglas, aplicacion/ los casos de uso e infraestructura/ el modelo, el Excel y la web."""
from pathlib import Path

from comun.infraestructura.pagina_web import PaginaOriginal

from .aplicacion import completar_caso, revisar_caso
from .aplicacion.procesar_publicacion import ProcesarPublicacion
from .dominio import repetidas
from .infraestructura import fila_excel
from .infraestructura.bd import historial_ancash, registrados
from .infraestructura.clasificador import ClasificadorDelitos
from .infraestructura.ubicar import Ubicador


class Detenciones:
    titulo = "Detenciones Áncash"
    hoja, tabla = "DETENCIONES", "Tabla1"
    # Para el front: qué exige aprobar y qué va debajo del título.
    obligatorios, campos = revisar_caso.OBLIGATORIOS, revisar_caso.CAMPOS
    campos_tipo, campos_largos = ("delito",), {"descripcion"}
    columnas_lista = [("fecha", "Fecha"), ("delito", "Delito"), ("distrito", "Distrito"), ("banda", "Banda"),
                      ("detenidos", "Det."), ("autoridad", "Autoridad"), ("origen", "Coordenada de")]

    corregir, validar = staticmethod(revisar_caso.corregir), staticmethod(revisar_caso.validar)
    mismo_hecho = staticmethod(repetidas.mismo_hecho)
    posible_repetida = staticmethod(repetidas.posible_repetida)
    # Lo que otra fuente del mismo hecho puede aportar (comun/dominio/alimentar.py).
    bloques, contrastar = completar_caso.BLOQUES, completar_caso.CONTRASTAR
    mejora, nota_vigente = staticmethod(completar_caso.mejora), staticmethod(completar_caso.nota_vigente)
    fila = staticmethod(fila_excel.fila)

    def __init__(self, raiz: Path, cfg: dict, *, sin_internet=False):
        self.raiz, self.cfg = raiz, cfg
        self.original = PaginaOriginal(4000, sin_internet=sin_internet)
        self.clasificador = self._procesar = None
        self.enlaces_bd, self.hechos_bd, self._leida = set(), [], None

    def preparar(self, bd: Path):
        """Carga el modelo una vez y vuelve a leer la BD solo si cambió."""
        if self.clasificador is None:
            self.clasificador = ClasificadorDelitos(self.raiz / self.cfg["modelo"])
        version = bd.stat().st_mtime_ns
        if self._leida == version:
            return
        self.enlaces_bd, self.hechos_bd = registrados(bd, self.hoja)
        ubicador = Ubicador(self.raiz / "data", [h[:4] for h in historial_ancash(bd, self.hoja)])
        self._procesar = ProcesarPublicacion(self.clasificador, ubicador, self.original)
        self._leida = version

    def procesar(self, p, publicada):
        return self._procesar.ejecutar(p, publicada)
