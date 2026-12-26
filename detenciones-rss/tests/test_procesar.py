import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # comun/

from comun.dominio.publicacion import Publicacion  # noqa: E402
from detenciones_rss.aplicacion.procesar_publicacion import ProcesarPublicacion  # noqa: E402

TITULO = "PNP detuvo a dos hombres por robo en Chimbote"


class Dobles:
    """Clasificador, ubicador y página original de prueba."""
    delitos, en_ancash, original = [("ROBO", .9)], "si", ""

    def clasificar(self, texto):
        return self.delitos

    def ubicar(self, texto):
        return dict(en_ancash=self.en_ancash, provincia="Santa", distrito="", latitud=None, longitud=None, origen="")

    def texto(self, enlace):
        return self.original


class ProcesarTests(unittest.TestCase):
    def ejecutar(self, titulo=TITULO, **cambios):
        d = Dobles()
        vars(d).update(cambios)
        noticia = Publicacion("https://medio.pe/a", titulo, "", "2026-12-20", "Medio")
        return ProcesarPublicacion(d, d, d).ejecutar(noticia, dt.datetime(2026, 12, 20))

    def test_descartes(self):
        self.assertEqual("no_es_detencion", self.ejecutar("Inauguran un parque en Huaraz"))
        self.assertEqual("fuera_de_ancash", self.ejecutar(en_ancash="no"))

    def test_lo_que_falta_queda_pendiente(self):
        r = self.ejecutar()
        self.assertEqual(("ROBO", "PENDIENTE", "detencion"), (r["datos"]["delito"], r["datos"]["distrito"], r["decision"]))

    def test_dudas_anotadas(self):
        r = self.ejecutar(delitos=[("PENDIENTE", .3)], en_ancash="")
        self.assertEqual("revisar", r["decision"])
        self.assertIn("elígelo o rechaza", r["nota"])
        self.assertIn("No se reconoce el lugar", r["nota"])
        self.assertIn("También podría ser: TID", self.ejecutar(delitos=[("ROBO", .9), ("TID", .6)])["nota"])


if __name__ == "__main__":
    unittest.main()
