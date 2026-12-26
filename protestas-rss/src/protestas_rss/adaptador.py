"""Conecta las piezas de protestas con el flujo común (comun/aplicacion/servicio.py). Aquí no van reglas:
dominio/ tiene las reglas, aplicacion/ los casos de uso e infraestructura/ el modelo, el Excel y la web."""
from pathlib import Path

from comun.dominio.publicacion import enlace_canonico, fecha_publicacion
from comun.infraestructura.pagina_web import PaginaOriginal

from .aplicacion import completar_caso, revisar_caso
from .aplicacion.procesar_publicacion import ProcesarPublicacion
from .dominio import repetidas
from .dominio.titulos import palabras
from .infraestructura import bd as registro
from .infraestructura.clasificador import Clasificador
from .infraestructura.fila_excel import TABLA, FilaExcel
from .infraestructura.ubicar import Ubicador


class Protestas:
    titulo = "Protestas Áncash"
    tabla = TABLA
    # Para el front: qué exige aprobar, de dónde sale el título y qué va debajo.
    obligatorios, campos = revisar_caso.OBLIGATORIOS, revisar_caso.CAMPOS
    campo_titulo, campos_tipo, campos_largos = "nombre", ("motivo", "tipo"), {"nombre"}
    columnas_lista = [("fecha", "Fecha"), ("nombre", "Nombre"), ("distrito", "Distrito"), ("motivo", "Motivo"),
                      ("tipo", "Tipo"), ("puntaje", "Puntos"), ("impacto", "Impacto")]

    corregir, validar = staticmethod(revisar_caso.corregir), staticmethod(revisar_caso.validar)
    mismo_hecho = staticmethod(repetidas.mismo_hecho)
    posible_repetida = staticmethod(repetidas.posible_repetida)
    # Lo que otra fuente del mismo hecho puede aportar (comun/dominio/alimentar.py).
    bloques, contrastar = completar_caso.BLOQUES, completar_caso.CONTRASTAR
    falta, mejora = staticmethod(completar_caso.falta), staticmethod(completar_caso.mejora)
    tras_alimentar = staticmethod(completar_caso.tras_alimentar)
    nota_vigente = staticmethod(completar_caso.nota_vigente)
    provisionales = staticmethod(completar_caso.provisionales)

    def __init__(self, raiz: Path, cfg: dict, *, sin_internet=False):
        self.raiz, self.cfg, self.hoja = raiz, cfg, cfg["hoja"]
        self.original = PaginaOriginal(4000, sin_internet=sin_internet)
        self.clasificador = self._procesar = self._fila = None
        self.enlaces_bd, self.hechos_bd, self._leida = set(), [], None

    def preparar(self, bd: Path):
        """Carga el modelo una vez y vuelve a leer la BD solo si cambió."""
        if self.clasificador is None:
            self.clasificador = Clasificador(self.raiz / self.cfg["modelo"])
        version = bd.stat().st_mtime_ns
        if self._leida == version:
            return
        filas = registro.filas(bd, self.hoja)
        ancash = [f for f in filas if registro.es_ancash(f)]
        self.enlaces_bd = {enlace_canonico(f["LINK REFERNCIA"]) for f in filas} - {""}
        self.hechos_bd = [dict(fecha=f["ID_FECHA"].date().isoformat(), distrito=str(f["DISTRITO"] or ""),
                               palabras=palabras(str(f["NOMBRE_ID"] or ""))) for f in ancash]
        self._procesar = ProcesarPublicacion(self.clasificador, Ubicador(self.raiz / "data", ancash), self.original)
        self._leida = version

    @staticmethod
    def ordenar(publicaciones):
        """De la más antigua a la más nueva, para que el caso que queda sea el del primer día."""
        return sorted(publicaciones, key=lambda p: fecha_publicacion(p.fecha))

    def procesar(self, p, publicada):
        return self._procesar.ejecutar(p, publicada)

    def fila(self, datos, enlace) -> dict:
        if self._fila is None:
            self._fila = FilaExcel((self.raiz / self.cfg["bd"]).resolve(), self.hoja)
        return self._fila.fila(datos, enlace)
