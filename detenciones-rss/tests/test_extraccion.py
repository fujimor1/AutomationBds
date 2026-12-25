import datetime as dt
import unittest

from detenciones_rss.dominio import extraccion


class ExtraccionTests(unittest.TestCase):
    def test_cifra_repetida_no_se_suma(self):
        texto = "Detienen a dos hombres en Huarmey. Agentes detuvieron a dos hombres armados."
        self.assertEqual((2, 2, 0), extraccion.detenidos(texto))

    def test_hombres_y_mujeres(self):
        self.assertEqual((3, 2, 1), extraccion.detenidos("Capturan a dos hombres y una mujer en Casma"))

    def test_sin_cifra_queda_pendiente(self):
        self.assertEqual("PENDIENTE", extraccion.detenidos("La policía capturó a la banda")[0])

    def test_banda_solo_si_se_nombra(self):
        self.assertEqual("Los Lobos del Sur", extraccion.banda("integrantes de la banda 'Los Lobos del Sur' en Casma"))
        self.assertEqual("Desconocido", extraccion.banda("Los agentes detuvieron a un hombre"))

    def test_fecha_ayer(self):
        self.assertEqual(dt.date(2026, 12, 23), extraccion.fecha_hecho("Ayer detuvieron a un hombre",
                                                                       dt.datetime(2026, 12, 24, 10)))


if __name__ == "__main__":
    unittest.main()
