import unittest

from postgres import conversion as c


class Conversion(unittest.TestCase):
    def test_lo_desconocido_queda_vacio(self):
        self.assertIsNone(c.texto("PENDIENTE"))
        self.assertIsNone(c.hora("DESCONOCIDO"))
        self.assertEqual(c.coordenadas("PENDIENTE", -77.5), (None, None))

    def test_valores_del_esquema(self):
        self.assertEqual((c.sexo("Masculino"), c.nacionalidad("Venezolana"), c.franja("Mañana")), ("M", "VE", "manana"))
        self.assertEqual(c.detenidos(1, 2, 0), (1, None, None))

    def test_opciones_de_protesta_como_en_el_catalogo(self):
        self.assertEqual(c.opcion("MES"), c.clave("MES O MÁS"))
        self.assertEqual(c.opcion("100-1000"), c.clave("DE 100 A 1000"))
        self.assertEqual(c.opcion("MARCHA"), "marcha")

    def test_ubigeo_lo_mas_preciso(self):
        lugares = [("020100", "Huaraz", "020000"), ("020105", "Independencia", "020100")]
        self.assertEqual(c.ubigeo(lugares, "HUARAZ", "independencia"), "020105")
        self.assertEqual(c.ubigeo(lugares, "Huaraz", "PENDIENTE"), "020100")
        self.assertEqual(c.ubigeo(lugares, "PENDIENTE", "Independencia"), "020000")


if __name__ == "__main__":
    unittest.main()
