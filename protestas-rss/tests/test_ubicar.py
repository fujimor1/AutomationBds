import unittest
from pathlib import Path

from protestas_rss.infraestructura.ubicar import Ubicador

DATOS = Path(__file__).resolve().parents[1] / "data"


class UbicarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u = Ubicador(DATOS)

    def lugar(self, texto):
        r = self.u.ubicar(texto)
        return r["provincia"], r["distrito"]

    def test_donde_protestan_y_no_de_donde_vienen(self):
        self.assertEqual(("Santa", "Chimbote"), self.lugar(
            "Comuneros de Pampas, provincia de Pallasca, llegaron hasta la ciudad de Chimbote para protestar"))

    def test_procedencia_si_no_dice_otro_sitio(self):
        r = self.u.ubicar("Protesta de pobladores de Chiquián por Hospital")
        self.assertEqual("Chiquian", r["distrito"])
        self.assertTrue(r["aviso"])

    def test_sede_sin_ciudad(self):
        r = self.u.ubicar("Docentes de la UNASAM protestan contra modificación de norma")
        self.assertEqual("Huaraz", r["distrito"])
        self.assertTrue(r["aviso"])

    def test_asentamiento_y_su_ciudad(self):
        self.assertEqual(("Huarmey", "Huarmey"), self.lugar("Trabajadores hacen plantón en el AAHH La Victoria - Huarmey"))

    def test_otra_region(self):
        self.assertEqual("no", self.u.ubicar("Pobladores protestan en Oxapampa, región Pasco")["en_ancash"])

    def test_sin_lugar_queda_vacio(self):
        self.assertEqual(("", ""), self.lugar("Movilización de pescadores artesanales"))


if __name__ == "__main__":
    unittest.main()
