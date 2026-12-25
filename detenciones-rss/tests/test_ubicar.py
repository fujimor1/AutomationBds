import unittest
from pathlib import Path

from detenciones_rss.infraestructura.ubicar import Ubicador

DATOS = Path(__file__).resolve().parents[1] / "data"
HISTORIAL = [("Chimbote", "DEPINCRI", -9.07, -78.59), ("Casma", "PNP", -9.47, -78.30)]


class UbicarTest(unittest.TestCase):
    def setUp(self):
        self.u = Ubicador(DATOS, HISTORIAL)

    def test_solo_nombra_la_unidad(self):
        r = self.u.ubicar("Agentes de la DEPINCRI Chimbote capturaron a dos sujetos")
        self.assertAlmostEqual(-9.07, r["latitud"], delta=.02)   # la sede local, no el punto de la BD
        self.assertEqual(("si", "Chimbote", "unidad a la que fueron llevados"),
                         (r["en_ancash"], r["distrito"], r["origen"]))

    def test_la_calle_de_la_detencion_manda_sobre_la_unidad(self):
        r = self.u.ubicar("En la avenida José Pardo de Chimbote detienen a un hombre, trasladado a la DEPINCRI Chimbote")
        self.assertEqual("calle de la detención", r["origen"])
        self.assertNotEqual(-9.07, r["latitud"])

    def test_comisaria_por_su_nombre(self):
        r = self.u.ubicar("Los detenidos fueron trasladados a la comisaría de Buenos Aires")
        self.assertEqual(("si", "Nuevo Chimbote"), (r["en_ancash"], r["distrito"]))
        self.assertIsNotNone(r["latitud"])

    def test_comisaria_que_se_llama_como_otro_distrito(self):
        r = self.u.ubicar("Fue trasladado a la comisaría San Pedro, en Chimbote")
        self.assertAlmostEqual(-9.049, r["latitud"], places=2)

    def test_otra_region(self):
        self.assertEqual("no", self.u.ubicar("Capturan a dos sujetos en Trujillo")["en_ancash"])

    def test_nombre_repetido_en_otra_region_no_descarta(self):
        self.assertNotEqual("no", self.u.ubicar("Un joven fue detenido en San Jacinto con droga")["en_ancash"])

    def test_sin_lugar_queda_pendiente(self):
        r = self.u.ubicar("Policía detiene a un hombre con droga")
        self.assertEqual(("PENDIENTE", None), (r["en_ancash"], r["latitud"]))


if __name__ == "__main__":
    unittest.main()
