import json
import tempfile
import unittest
from pathlib import Path

from incidentes_rss.infraestructura.calles import Calles, partes
from incidentes_rss.infraestructura.local.frases import extraer

VIAS = [
    {"id": 1, "nombre": "Avenida Mariscal Toribio de Luzuriaga",
     "nodos": [[10, -9.5280, -77.5280, "020101"], [11, -9.5290, -77.5280, "020101"]]},
    {"id": 2, "nombre": "Jir\u00f3n San Mart\u00edn",
     "nodos": [[11, -9.5290, -77.5280, "020101"], [12, -9.5290, -77.5270, "020101"]]},
    {"id": 3, "nombre": "Jir\u00f3n San Mart\u00edn", "nodos": [[30, -9.0700, -78.5900, "021801"]]},
]


class CallesTest(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        ruta = Path(carpeta.name) / "calles.json"
        ruta.write_text(json.dumps(VIAS), encoding="utf-8")
        self.calles = Calles(ruta)

    def test_nombre_abreviado_con_provincia(self):
        self.assertIsNotNone(self.calles.calle("0201", "avenida Luzuriaga"))
        self.assertIsNone(self.calles.calle("02", "avenida Luzuriaga"))

    def test_homonimas_alejadas_quedan_sin_punto(self):
        self.assertIsNone(self.calles.calle("02", "jir\u00f3n San Mart\u00edn"))

    def test_cruce_es_el_nodo_compartido(self):
        lat, lon, _ = self.calles.cruce("02", "avenida Mariscal Toribio de Luzuriaga",
                                        "San Mart\u00edn")
        self.assertEqual((-9.5290, -77.5280), (lat, lon))

    def test_nombre_con_dos_tipos_seguidos(self):
        self.assertEqual(("avenida", frozenset({"grau"})), partes("Avenida Prolongación Grau"))

    def test_calles_que_casi_se_tocan(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        ruta = Path(carpeta.name) / "c.json"
        ruta.write_text(json.dumps([
            {"id": 1, "nombre": "Avenida Primera",
             "nodos": [[1, -9.5000, -77.5000, "020101"], [2, -9.5010, -77.5000, "020101"]]},
            {"id": 2, "nombre": "Avenida Segunda",
             "nodos": [[3, -9.5005, -77.5003, "020101"], [4, -9.5005, -77.5020, "020101"]]},
            {"id": 3, "nombre": "Avenida Lejana",
             "nodos": [[5, -9.5005, -77.5030, "020101"], [6, -9.5005, -77.5040, "020101"]]},
        ]), encoding="utf-8")
        calles = Calles(ruta)
        self.assertIsNotNone(calles.cruce("02", "avenida Primera", "avenida Segunda"))
        self.assertIsNone(calles.cruce("02", "avenida Primera", "avenida Lejana"))

    def test_frente_a_tiene_prioridad_sobre_la_avenida(self):
        pistas, nombres = extraer("Volcadura en la v\u00eda de Evitamiento frente a Cambio Puente "
                                  "Despiste de cami\u00f3n", set())
        self.assertEqual("Cambio Puente", pistas["lugar"])
        self.assertEqual("v\u00eda de Evitamiento", pistas["via"])
        self.assertIn("Cambio Puente", nombres)

    def test_extrae_las_dos_vias(self):
        pistas, _ = extraer("Choque en la avenida Luzuriaga con jir\u00f3n San Mart\u00edn dej\u00f3 heridos", set())
        self.assertEqual(("avenida Luzuriaga", "jir\u00f3n San Mart\u00edn"), (pistas["via"], pistas["cruce"]))


if __name__ == "__main__":
    unittest.main()
