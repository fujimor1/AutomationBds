import unittest

from detenciones_rss.dominio.delitos import OTRO, categorias


class CategoriasTest(unittest.TestCase):
    def test_variantes_de_escritura(self):
        self.assertEqual({"HURTO"}, categorias("Hurto "))
        self.assertEqual({"MINERÍA ILEGAL"}, categorias("minería ilegal"))

    def test_varios_delitos_en_una_celda(self):
        self.assertEqual({"TIAF", "TID"}, categorias("TIAF-TID"))

    def test_drogadiccion_no_es_trafico(self):
        self.assertEqual({"CONDUCCIÓN EN EBRIEDAD"},
                         categorias("Conducción en estado de ebriedad y/o drogadicción"))

    def test_raro_y_desconocido(self):
        self.assertEqual({OTRO}, categorias("Cohecho"))
        self.assertEqual(set(), categorias("Desconocido"))


if __name__ == "__main__":
    unittest.main()
