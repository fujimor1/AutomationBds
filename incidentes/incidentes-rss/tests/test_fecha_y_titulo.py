import unittest
from datetime import date

from incidentes_rss.dominio.incidente import Publicacion
from incidentes_rss.infraestructura.local.fechas import fecha_del_hecho
from incidentes_rss.infraestructura.local.titulos import titulo_de

HOY = date(2026, 11, 27)


def fecha(texto):
    hallada = fecha_del_hecho(texto, HOY)
    return hallada and hallada[0]


class FechaTest(unittest.TestCase):
    def test_fecha_escrita_del_accidente(self):
        self.assertEqual(date(2026, 11, 19), fecha(
            "El atropello ocurrió el pasado 19 de noviembre. La camioneta fue intervenida este 27 de noviembre"))

    def test_ayer(self):
        self.assertEqual(date(2026, 11, 26), fecha("El accidente ocurrió ayer en Yanac"))

    def test_sin_fecha(self):
        self.assertIsNone(fecha("Despiste de un bus en Yanac deja heridos"))

    def test_fecha_de_otra_cosa_no_cuenta(self):
        self.assertIsNone(fecha("El Reinfo vence el 3 de noviembre según la norma"))


class TituloTest(unittest.TestCase):
    def test_sin_adornos_ni_cortes_en_abreviaturas(self):
        titulo = titulo_de(Publicacion("x", "\U0001f534 FALLECE LA LIC...",
                                       "FALLECE EN ACCIDENTE LA LIC. ANA RUIZ EN CONOCOCHA", "", "x"))
        self.assertIn("lic. ana ruiz", titulo)
        self.assertNotIn("\U0001f534", titulo)


if __name__ == "__main__":
    unittest.main()
