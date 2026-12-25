import unittest
from datetime import date

from incidentes_rss.dominio.mismo_hecho import agrupar, rasgos

HOY = date(2026, 11, 27)


def grupos(*textos):
    return sorted(agrupar([rasgos(t, HOY) for t in textos]))


class MismoHechoTest(unittest.TestCase):
    def test_misma_empresa_y_vehiculo(self):
        self.assertEqual([[0, 1]], grupos(
            "Bus de la empresa San Francisco queda al borde de un abismo en Yanac",
            "Pasajeros escapan por las ventanas del bus de la empresa San Francisco en Corongo"))

    def test_misma_placa_con_letras_disfrazadas(self):
        self.assertEqual([[0, 1]], grupos(
            "Ubican camioneta de placa F4D-832 tras atropello en Catac",
            "UBICAN VEH\u00cdCULO DE 4TR0P3LL0 de placa F4D-832 en Conococha"))

    def test_vehiculos_distintos_no_se_unen(self):
        self.assertEqual([[0], [1]], grupos(
            "Cami\u00f3n con balones de gas vuelca en la v\u00eda de Evitamiento frente a Cambio Puente",
            "Motociclista herido en la v\u00eda de Evitamiento frente a Cambio Puente"))

    def test_el_pie_fijo_de_un_medio_no_une(self):
        pie = " Comparte esta información ciudadano #AlertaVial #NoticiasAncash #SeguridadVial"
        self.assertEqual([[0], [1]], grupos(
            "Caida de piedras y lodo en la carretera Huaraz Pariacoto afecta camiones y buses" + pie,
            "Bus se cuneto tras pasar el tunel en la ruta de Lima a Huari sin heridos" + pie))

    def test_cada_union_queda_explicada(self):
        razones = {}
        agrupar([rasgos(t, HOY) for t in (
            "Ubican camioneta de placa F4D-832 tras atropello en Catac",
            "Intervienen veh\u00edculo de placa F4D-832 por atropello en Conococha")], razones)
        self.assertIn("misma placa F4D832", razones[0][1])

    def test_otra_empresa_no_se_une(self):
        self.assertEqual([[0], [1]], grupos(
            "Bus de la empresa Sifuentes se despista en la ruta de Lima a Huari",
            "Bus de la empresa Turismo se despista en la ruta de Lima a Huari"))


if __name__ == "__main__":
    unittest.main()
