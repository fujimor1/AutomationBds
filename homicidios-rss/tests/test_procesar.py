import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # comun/

from comun.dominio.publicacion import Publicacion  # noqa: E402
from homicidios_rss.aplicacion.procesar_publicacion import ProcesarPublicacion  # noqa: E402


class Dobles:
    """Clasificador, geocodificador y página original de prueba."""
    decision, original = "si", ""

    def clasificar(self, titulo, descripcion=""):
        return {"decision": self.decision, "probabilidad": .8}

    def buscar(self, lugar, distrito, provincia):
        return -9.0, -78.5, "distrito"

    def texto(self, enlace):
        return self.original


class ProcesarTests(unittest.TestCase):
    def ejecutar(self, titulo, **cambios):
        d = Dobles()
        vars(d).update(cambios)
        noticia = Publicacion("https://medio.pe/a", titulo, "", "2026-12-20", "Medio")
        return ProcesarPublicacion(d, d, d, {}).ejecutar(noticia, dt.datetime(2026, 12, 20))

    def test_descartes(self):
        self.assertEqual("no_es_homicidio", self.ejecutar("Asesinan a un hombre en Chimbote", decision="no"))
        self.assertEqual("fuera_de_ancash", self.ejecutar("Asesinan a un hombre en Trujillo, La Libertad"))

    def test_avisos_y_coordenadas(self):
        r = self.ejecutar("Asesinan a dos hombres en Chimbote, Áncash", decision="revisar")
        self.assertIn("El modelo duda", r["nota"])
        self.assertIn("más de una víctima", r["nota"])
        self.assertEqual((-9.0, -78.5, "distrito"),
                         tuple(r["datos"][k] for k in ("latitud", "longitud", "precision_coordenadas")))

    def test_la_pagina_original_completa_la_hora(self):
        titulo = "Asesinan a un hombre en Chimbote, Áncash"
        self.assertEqual("Desconocido", self.ejecutar(titulo)["datos"]["hora"])
        self.assertEqual("21:00", self.ejecutar(titulo, original="El crimen ocurrió a las 9:00 p. m. en Chimbote.")["datos"]["hora"])


if __name__ == "__main__":
    unittest.main()
