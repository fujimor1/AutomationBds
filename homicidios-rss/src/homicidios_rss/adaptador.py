"""Conecta las piezas de homicidios con el flujo común (comun/aplicacion/servicio.py). Aquí no van reglas:
dominio/ tiene las reglas, aplicacion/ los casos de uso e infraestructura/ el modelo, el Excel y la web."""
from pathlib import Path

from comun.dominio.publicacion import enlace_canonico
from comun.infraestructura.pagina_web import PaginaOriginal

from .aplicacion import completar_caso, revisar_caso
from .aplicacion.procesar_publicacion import ProcesarPublicacion
from .dominio import extraccion, repetidas
from .infraestructura import excel, fila_excel
from .infraestructura.clasificador import ClasificadorHomicidios
from .infraestructura.geocodificar import Geocodificador


class Homicidios:
    titulo = "Homicidios Áncash"
    hoja, tabla = excel.HOJA, excel.TABLA
    campos, campos_tipo = revisar_caso.CAMPOS, ("nombre_com",)   # campos_tipo: lo que el front muestra debajo del título
    columnas_lista = [("fecha", "Fecha"), ("nombre_com", "Víctima"), ("edad", "Edad"), ("distrito", "Distrito"),
                      ("movil", "Móvil")]

    corregir, validar = staticmethod(revisar_caso.corregir), staticmethod(revisar_caso.validar)
    otra_victima, para_incidentes = staticmethod(revisar_caso.otra_victima), staticmethod(revisar_caso.para_incidentes)
    mismo_hecho = staticmethod(repetidas.mismo_hecho)
    posible_repetida = staticmethod(repetidas.posible_repetida)
    # Lo que otra fuente del mismo hecho puede aportar (comun/dominio/alimentar.py).
    bloques, contrastar = completar_caso.BLOQUES, completar_caso.CONTRASTAR
    mejora, distinto = staticmethod(completar_caso.mejora), staticmethod(completar_caso.distinto)
    fila = staticmethod(fila_excel.fila)

    def __init__(self, raiz: Path, cfg: dict, *, sin_internet=False):
        self.raiz, self.cfg, self.sin_internet = raiz, cfg, sin_internet
        self.original = PaginaOriginal(6000, sin_internet=sin_internet)   # el artículo trae la hora y detalles que el RSS recorta
        self.clasificador = self._procesar = None
        self.enlaces_bd, self.hechos_bd, self._leida = set(), [], None

    def preparar(self, bd: Path):
        """Carga el modelo una vez y vuelve a leer la BD solo si cambió."""
        if self.clasificador is None:
            self.clasificador = ClasificadorHomicidios(self.raiz / self.cfg["modelo"])
        version = bd.stat().st_mtime_ns
        if self._leida == version:
            return
        filas = list(excel.filas(bd))
        ancash = [f for f in filas if excel.es_ancash(f)]
        self.enlaces_bd = {enlace_canonico(f["LINK"]) for f in filas} - {""}
        self.hechos_bd = [d for f in ancash if (d := excel.como_datos(f))]
        lugares = extraccion.cargar_lugares(
            (f["ID_PROVINCIA"], f["DISTRITO"], f["LATITUD"], f["LONGITUD"]) for f in ancash)
        geo = Geocodificador(self.raiz / "data" / "cache_coordenadas.json",
                             {k: v for k, v in lugares.items() if v}, en_linea=not self.sin_internet)
        self._procesar = ProcesarPublicacion(self.clasificador, geo, self.original, lugares)
        self._leida = version

    def procesar(self, p, publicada):
        return self._procesar.ejecutar(p, publicada)
