import tempfile
import unittest
from pathlib import Path

from comun.dominio.publicacion import Publicacion
from lector.registro import Registro
from lector.reparto import repartir


def noticia(n):
    return Publicacion(f"https://ejemplo.pe/{n}", f"Noticia {n}", "", "2026-12-20", "Prueba")


class Filtro:
    def __init__(self, falla=False):
        self.falla, self.recibidas = falla, []

    def entregar(self, publicaciones, fallos, total):
        if self.falla:
            raise RuntimeError("sin modelo")
        self.recibidas += [p.enlace for p in publicaciones]

    def marcas(self, enlaces):
        return {e: ("aceptada", "") for e in enlaces if e in self.recibidas}


class Reparto(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.registro = Registro(Path(carpeta.name) / "n.sqlite3")
        self.addCleanup(self.registro.cerrar)

    def test_todas_pasan_por_todos_y_quedan_marcadas(self):
        filtros = {"a": Filtro(), "b": Filtro()}
        r = repartir(self.registro, filtros, [noticia(1), noticia(1), noticia(2)], [], 1)
        self.assertEqual(r, {"leidas": 2, "nuevas": 2})
        self.assertEqual(filtros["a"].recibidas, filtros["b"].recibidas)
        for n in self.registro.ultimas():
            self.assertEqual(set(n["marcas"]), {"a", "b"})

    def test_un_filtro_caido_no_detiene_y_recibe_despues(self):
        filtros = {"a": Filtro(falla=True), "b": Filtro()}
        with self.assertLogs("lector", "ERROR"):
            repartir(self.registro, filtros, [noticia(1)], [], 1)
        self.assertEqual(filtros["b"].recibidas, [noticia(1).enlace])
        filtros["a"].falla = False
        repartir(self.registro, filtros, [noticia(2)], [], 1)   # la 1 ya salió del feed
        self.assertEqual(set(filtros["a"].recibidas), {noticia(1).enlace, noticia(2).enlace})


if __name__ == "__main__":
    unittest.main()
