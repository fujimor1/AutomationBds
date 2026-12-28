import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from front.features.descargas.rutas import excels


class Descargas(unittest.TestCase):
    def test_solo_los_excel_de_las_bd_que_existen(self):
        with tempfile.TemporaryDirectory() as carpeta:
            hay = Path(carpeta) / "BD_A.xlsx"
            hay.write_bytes(b"x")
            estado = SimpleNamespace(config=None, modulos={
                "a": SimpleNamespace(auto=SimpleNamespace(bd=hay)),
                "b": SimpleNamespace(auto=SimpleNamespace(bd=Path(carpeta) / "falta.xlsx")),
                "c": SimpleNamespace(auto=None)})
            self.assertEqual(excels(estado), {"a": hay})


if __name__ == "__main__":
    unittest.main()
