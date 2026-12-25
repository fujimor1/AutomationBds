import csv
import tempfile
import unittest
from pathlib import Path

from incidentes_rss.dominio.incidente import Ubicacion
from incidentes_rss.infraestructura.geografia import CatalogoReferencias

PROYECTO = Path(__file__).resolve().parents[1]
CAMPOS = ["tipo", "clase", "nombre", "ubigeo", "latitud", "longitud", "fuente", "kilometro"]


class LugaresDescargadosTest(unittest.TestCase):
    def catalogo(self, filas):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        ruta = Path(carpeta.name) / "lugares.csv"
        with ruta.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.DictWriter(archivo, CAMPOS)
            escritor.writeheader()
            escritor.writerows(dict(zip(CAMPOS, f)) for f in filas)
        return CatalogoReferencias(PROYECTO / "data/referencias.csv", lugares=ruta)

    def test_nombre_unico_da_distrito_y_punto(self):
        c = self.catalogo([("toponimo", "centro poblado", "Villa Prueba", "020804", -9.4, -78.3, "f", "")])
        zona = Ubicacion("02", "\u00c1ncash")
        self.assertEqual("020804", c.distrito_de(zona, "Villa Prueba"))
        self.assertEqual("referencia", c.buscar(zona, {"lugar": "Villa Prueba"}).precision)

    def test_homonimos_alejados_quedan_pendientes(self):
        c = self.catalogo([("toponimo", "centro poblado", "Villa Prueba", "020804", -9.4, -78.3, "f", ""),
                           ("toponimo", "centro poblado", "Villa Prueba", "021001", -9.3, -77.1, "f", "")])
        self.assertEqual("", c.distrito_de(Ubicacion("02", "\u00c1ncash"), "Villa Prueba"))


if __name__ == "__main__":
    unittest.main()
