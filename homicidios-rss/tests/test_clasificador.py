import datetime as dt
import unittest

from homicidios_rss.dominio import extraccion
from homicidios_rss.dominio.reglas import decidir
from homicidios_rss.infraestructura.texto import para_modelo

PUBLICADA = dt.datetime(2026, 12, 10, 9, 0)


class DecisionTest(unittest.TestCase):
    def test_frase_clave_y_modelo(self):
        self.assertEqual("homicidio", decidir(.8, "Asesinan a balazos a un joven en Chimbote"))
        self.assertEqual("revisar", decidir(.2, "Asesinan a balazos a un joven en Chimbote"))

    def test_palabras_de_politica_no_bastan(self):
        self.assertEqual("no", decidir(.4, "Ampliar el Reinfo favorece el sicariato y el crimen organizado"))
        self.assertEqual("no", decidir(.4, "Capturan a requisitoriado por homicidio culposo"))

    def test_muerte_por_accidente_la_ve_una_persona(self):
        self.assertEqual("revisar", decidir(.9, "Joven muere baleado y luego ocurre un despiste"))

    def test_letras_disfrazadas(self):
        self.assertIn("asesinado", para_modelo("𝐀𝐒𝐄𝐒𝐈𝐍@D0 ... asesin4do"))


class LugarYFechaTest(unittest.TestCase):
    def test_otra_region(self):
        self.assertEqual("no", extraccion.en_ancash("Asesinan a comerciante en Trujillo"))

    def test_el_hospital_no_es_el_lugar(self):
        datos = extraccion.extraer("Áncash: balean a hombre en Casma y fue trasladado al hospital de Chimbote",
                                   PUBLICADA, {})
        self.assertEqual("Casma", datos["provincia"])

    def test_santa_suelto_no_es_ancash(self):
        self.assertNotEqual("si", extraccion.en_ancash("La Santa Sede condena el crimen"))

    def test_fecha_cercana_al_hecho(self):
        datos = extraccion.extraer("Por el aniversario del 1 de diciembre hubo desfile. " + "x " * 120 +
                                   "El joven fue asesinado el 8 de diciembre.", PUBLICADA, {})
        self.assertEqual("2026-12-08", datos["fecha"])


if __name__ == "__main__":
    unittest.main()
