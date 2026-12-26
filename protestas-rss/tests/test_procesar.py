import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # donde está comun/

from comun.dominio.publicacion import Publicacion  # noqa: E402
from comun.infraestructura.pagina_web import PaginaOriginal  # noqa: E402
from protestas_rss.aplicacion.procesar_publicacion import ProcesarPublicacion  # noqa: E402

NOTICIA = Publicacion("https://medio.pe/a", "Docentes hacen plantón en Huaraz", "", "2026-12-20", "Medio")


class Clasificador:
    decision, seguridad = "si", .9

    def clasificar(self, texto):
        return self.decision, .8

    def motivo_de(self, texto):
        return "Laboral", self.seguridad


class Ubicador:
    en_ancash = "si"

    def ubicar(self, texto, tipo=""):
        self.texto = texto
        return dict(en_ancash=self.en_ancash, provincia="Huaraz", distrito="", lugar="", latitud=None, longitud=None,
                    origen="", aviso="")


class Pagina:
    def __init__(self, texto=""):
        self.devuelve = texto

    def texto(self, enlace):
        return self.devuelve


class ProcesarTests(unittest.TestCase):
    def setUp(self):
        self.c, self.u = Clasificador(), Ubicador()

    def ejecutar(self, original=""):
        return ProcesarPublicacion(self.c, self.u, Pagina(original)).ejecutar(NOTICIA, dt.datetime(2026, 12, 20))

    def test_descartes(self):
        for decision, motivo in (("no", "no_es_protesta"), ("anuncio", "solo_anuncio")):
            self.c.decision = decision
            self.assertEqual(motivo, self.ejecutar())
        self.c.decision, self.u.en_ancash = "si", "no"
        self.assertEqual("fuera_de_ancash", self.ejecutar())

    def test_lo_dudoso_queda_anotado_y_lo_que_falta_pendiente(self):
        self.c.decision, self.c.seguridad = "revisar", .2
        r = self.ejecutar("Texto completo")
        self.assertIn("confírmalo", r["nota"])
        self.assertIn("Motivo poco seguro", r["nota"])
        self.assertEqual("PENDIENTE", r["datos"]["distrito"])
        self.assertTrue(self.u.texto.endswith("Texto completo"))

    def test_si_el_medio_falla_se_sigue_con_el_rss(self):
        with patch("comun.infraestructura.pagina_web.descargar", side_effect=OSError("caído")):
            self.assertEqual("", PaginaOriginal(4000).texto(NOTICIA.enlace))


if __name__ == "__main__":
    unittest.main()
