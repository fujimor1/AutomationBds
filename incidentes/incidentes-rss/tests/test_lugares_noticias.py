import unittest
from pathlib import Path

from incidentes_rss.dominio.incidente import Publicacion, Ubicacion
from incidentes_rss.infraestructura.local.clasificador import ClasificadorLocal
from incidentes_rss.infraestructura.local.frases import extraer, limpiar
from incidentes_rss.infraestructura.local.lugares import PENDIENTE, Lugares

UBIGEO = Path(__file__).resolve().parents[1] / "data" / "ubigeo.csv"


@unittest.skipUnless(UBIGEO.exists(), "Falta data/ubigeo.csv")
class LugaresNoticiasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lugares = Lugares(UBIGEO)

    def lugar(self, texto):
        r = self.lugares.reconocer(limpiar(texto))
        return r["provincia"], r["distrito"]

    def test_ruta_con_guion_largo_no_tapa_el_distrito_declarado(self):
        self.assertEqual(("Recuay", "Marca"), self.lugar(
            "ANCASH RECUAY ACCIDENTE EN EL DISTRITO DE MARCA. En el sector Cabra Cuta, en la carretera "
            "Pativilca–Huaraz, jurisdicción del distrito de Marca, provincia de Recuay."))

    def test_origen_de_las_personas_no_es_el_lugar(self):
        self.assertEqual(("Yungay", PENDIENTE), self.lugar(
            "Volcadura en la vía Yungay – Yanama. Iban pobladores del distrito de Llumpa. #Llumpa #Yanama"))
        self.assertEqual(("Yungay", PENDIENTE), self.lugar(
            "Volcadura en la vía Yungay – Yanama. Iban pobladores del distrito de Llumpa. #Llumpa #Yanama #Yungay"))
        self.assertEqual(("Huari", "San Marcos"), self.lugar(
            "SAN MARCOS || Tragedia en Quinhuaragra. El chófer era de Catac."))
        self.assertEqual(("Casma", "Casma"), self.lugar(
            "Detienen al alcalde electo del distrito de Comandante Noel tras un choque en el distrito de Casma"))

    def test_provincia_declarada_pesa_mas_que_la_etiqueta(self):
        self.assertEqual("Casma", self.lugar(
            "#CHIMBOTE | Tráiler vuelca en el sector de Playa Tortugas (provincia de Casma)")[0])

    def test_ruta_entre_dos_provincias_queda_pendiente(self):
        for texto in ("Accidente en la ruta #Huaraz - #Recuay", "Choque en la vía que conecta Huaraz con Recuay",
                      "Accidente en la vía Pativilca Huaraz"):
            self.assertEqual((PENDIENTE, PENDIENTE), self.lugar(texto), texto)

    def test_ruta_ajena_al_hecho_no_quita_la_provincia(self):
        self.assertEqual("Huaraz", self.lugar(
            "#Huaraz Accidente en Los Olivos con un bus que cubre la ruta Huaraz–Chimbote")[0])
        self.assertEqual("Huaraz", self.lugar("HUARAZ – Un auto chocó contra un poste")[0])

    def test_otra_region_con_nombre_de_distrito(self):
        r = self.lugares.reconocer("#PATAZ Camioneta cae en la provincia de Pataz, La Libertad. #NoticiasHuaraz")
        self.assertEqual("no", r["en_ancash"])

    def test_etiquetas_de_la_pagina_y_del_final(self):
        self.assertEqual("Huaraz", self.lugar("Triple choque en el ingreso a Huaraz. #Áncash #CatacInforma")[0])
        self.assertEqual("Casma", self.lugar("#Áncash | Patrullero choca en Casma. #Casma #NuevoChimbote")[0])
        self.assertEqual("Yungay", self.lugar("#Yungay Combi cae a una pendiente #NotiHuariDigital")[0])
        self.assertEqual(("Santa", "Nuevo Chimbote"), self.lugar(
            "Chimbote Perú Noticias Posted\n\n#NuevoChimbote | Suboficial fallece en la vía de Evitamiento"))

    def test_ruta_entre_provincias_se_resuelve_con_el_paraje(self):
        class Neutro:
            def predict_proba(self, textos):
                return [[.5, .5] for _ in textos]

        def ubicar(_, provincia, nombres):
            if provincia == "Huaraz" and "San Nicolás" in nombres:
                return "San Nicolás", Ubicacion("020101", "Áncash", "Huaraz", "Huaraz")

        datos = ClasificadorLocal(Path("no-existe"), UBIGEO, predictor=Neutro(), ubicar=ubicar).clasificar(
            Publicacion("https://x.pe/1", "Áncash: accidente de tránsito", "En el sector San Nicolás, en la vía que "
                        "conecta Huaraz con Recuay.", "2026-12-24T10:00:00+00:00", "x"))
        self.assertEqual(("Huaraz", "Huaraz"), (datos["provincia"], datos["distrito"]))
        self.assertIn("confirmar", datos["observacion"])

    def test_nombre_cortado_se_completa(self):
        pistas, _ = extraer("Reportado en el sector Cabra...\n\nReportado en el sector Cabra Cuta, en la vía", set())
        self.assertEqual("sector Cabra Cuta", pistas["lugar"])


if __name__ == "__main__":
    unittest.main()
