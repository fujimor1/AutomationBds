import unittest
from pathlib import Path

from incidentes_rss.dominio.incidente import Publicacion
from incidentes_rss.infraestructura.local.clasificador import ClasificadorLocal

UBIGEO = Path(__file__).resolve().parents[1] / "data/ubigeo.csv"


class Fijo:
    def __init__(self, valor):
        self.valor = valor

    def predict_proba(self, textos):
        return [[1 - self.valor, self.valor]]


def clasificar(texto, probabilidad):
    clasificador = ClasificadorLocal(Path("sin-usar"), UBIGEO, predictor=Fijo(probabilidad))
    return clasificador.clasificar(Publicacion("https://x.pe/1", texto, "", "2026-12-02T10:00:00", "x"))


class ClasificadorLocalTest(unittest.TestCase):
    def test_accidente_en_ancash_sin_distrito_queda_vacio(self):
        datos = clasificar("CARHUAZ: persona atropellada por una ambulancia en Huaraz", .6)
        self.assertEqual(("incluir", "\u00c1ncash", "", ""),
                         tuple(datos[c] for c in ("decision", "departamento", "provincia", "distrito")))

    def test_otra_region_se_descarta(self):
        self.assertEqual("descartar", clasificar("Choque frontal en Cajamarca", .9)["decision"])

    def test_sin_senal_ni_probabilidad_se_descarta(self):
        self.assertEqual("descartar", clasificar("Feria cultural en Huaraz", .1)["decision"])

    def test_dudoso_pasa_a_revision(self):
        datos = clasificar("Bus varado en Huarmey por la quebrada", .8)
        self.assertEqual(("revisar", "ACCIDENTE VEHICULAR"), (datos["decision"], datos["motivo"]))
