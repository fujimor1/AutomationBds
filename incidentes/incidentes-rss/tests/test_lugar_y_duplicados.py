import unittest
from datetime import date

from incidentes_rss.dominio.deduplicacion import Coincidencia, comparar
from incidentes_rss.dominio.incidente import Incidente, Motivo, Ubicacion
from incidentes_rss.infraestructura.local.frases import extraer, limpiar

HECHO = ("La directora Rosa Elena Quispe Tello falleci\u00f3 al volcar su camioneta cerca de la "
         "laguna cuando retornaba de una comisi\u00f3n de trabajo durante la madrugada con intensa neblina")


def incidente(texto, ubigeo="02", **detalles):
    return Incidente(texto[:9], Motivo.ACCIDENTE, date(2026, 11, 27), Ubicacion(ubigeo, "\u00c1ncash"),
                     texto[:60], "https://x.pe", detalles, True, (texto,))


class LugarTest(unittest.TestCase):
    def test_institucion_y_destino_no_cuentan_como_lugar(self):
        limpio = limpiar("Directora del Hospital de Huari muere en bus rumbo a Parobamba")
        self.assertNotIn("Huari", limpio)
        self.assertNotIn("Parobamba", limpio)

    def test_extrae_sitio_y_tramo_literales(self):
        pistas, nombres = extraer("Choque en el sector La Yeser\u00eda, carretera Pomachaca - Masin", set())
        self.assertEqual("sector La Yeser\u00eda", pistas["lugar"])
        self.assertEqual(("Pomachaca", "Masin"), (pistas["tramo_desde"], pistas["tramo_hasta"]))
        self.assertIn("La Yeser\u00eda", nombres)


class DuplicadoTest(unittest.TestCase):
    def test_copia_casi_igual_es_el_mismo(self):
        self.assertEqual(Coincidencia.MISMO, comparar(incidente(HECHO + " hoy"), incidente(HECHO)))

    def test_otra_zona_con_la_misma_persona_se_sugiere(self):
        self.assertEqual(Coincidencia.DUDOSO,
                         comparar(incidente(HECHO, "0210"), incidente(HECHO, "0217")))

    def test_hechos_diferentes_no_se_unen(self):
        otro = ("Un mototaxista atropell\u00f3 a un menor frente al mercado central y los vecinos "
                "pidieron rompemuelles a las autoridades municipales despu\u00e9s del suceso")
        self.assertEqual(Coincidencia.DISTINTO, comparar(incidente(otro), incidente(HECHO)))

    def test_placas_distintas_impiden_unir(self):
        self.assertEqual(Coincidencia.DUDOSO, comparar(incidente(HECHO, placa="ABC-123"),
                                                       incidente(HECHO, placa="XYZ-987")))


if __name__ == "__main__":
    unittest.main()
