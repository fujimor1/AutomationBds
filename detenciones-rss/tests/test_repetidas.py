import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # comun/

from comun.dominio.alimentar import alimentar, contrastes  # noqa: E402
from detenciones_rss.adaptador import Detenciones  # noqa: E402
from detenciones_rss.dominio.delitos import PENDIENTE  # noqa: E402


class RepetidasTests(unittest.TestCase):
    def test_lo_que_falta_no_es_una_diferencia(self):
        auto = Detenciones(Path("."), {})
        a = dict(fecha="2026-12-20", delito="Robo", distrito="Chimbote", detenidos=3)
        for cambio, esperado in ((dict(detenidos=PENDIENTE), True), (dict(distrito=PENDIENTE), True),
                                 (dict(detenidos=2), False), (dict(distrito="Huaraz"), False),
                                 (dict(distrito=PENDIENTE, detenidos=PENDIENTE), False), (dict(fecha="2026-12-23"), False)):
            self.assertEqual(esperado, auto.posible_repetida(a, a | cambio), cambio)

    def test_otra_fuente_completa_y_si_contradice_avisa(self):
        auto = Detenciones(Path("."), {})
        caso = dict(delito="Robo", detenidos=PENDIENTE, hombres=PENDIENTE, mujeres=PENDIENTE, banda="Desconocido", autoridad="PNP",
                    provincia="Santa", distrito="Chimbote", latitud=-9.1, longitud=-78.5, origen="punto habitual del distrito")
        otra = caso | dict(delito="Hurto", detenidos=3, hombres=2, mujeres=1, banda="Los X", latitud=-9.2, origen="calle de la detención")
        self.assertTrue(alimentar(auto, caso, [("l", "Radio", otra)]))
        self.assertEqual((3, 2, 1, "Los X", "Robo", -9.2), tuple(caso[k] for k in ("detenidos", "hombres", "mujeres", "banda", "delito", "latitud")))
        self.assertEqual({"delito": "Otra fuente dice Hurto · Radio"}, contrastes(auto, caso, [("l", "Radio", otra)]))


if __name__ == "__main__":
    unittest.main()
