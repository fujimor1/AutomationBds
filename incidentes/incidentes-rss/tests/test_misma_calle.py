import unittest
from datetime import date

from incidentes_rss.dominio.mismo_hecho import agrupar, rasgos

# Nombres y lugar inventados.
UNA = rasgos("Familiares despiden a la menor atropellada por una camioneta la tarde del sábado en el pasaje San Ejemplo, "
             "mientras jugaba frente a su vivienda. Vecinos piden justicia.", date(2026, 12, 26))


class MismaCalle(unittest.TestCase):
    def test_el_velorio_se_une_con_el_accidente(self):
        otra = rasgos("Dan último adiós a niña atropellada por camioneta en el pasaje San Ejemplo. La menor jugaba frente "
                      "a su vivienda cuando ocurrió.", date(2026, 12, 28))
        self.assertEqual(agrupar([UNA, otra]), [[0, 1]])

    def test_otra_calle_no_se_une(self):
        otra = rasgos("Anciano atropellado por camioneta en el jirón Distinto cuando cruzaba hacia el mercado.",
                      date(2026, 12, 27))
        self.assertEqual(len(agrupar([UNA, otra])), 2)


if __name__ == "__main__":
    unittest.main()
