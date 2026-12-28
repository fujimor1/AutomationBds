import os
import tempfile
import unittest
from pathlib import Path

from lector.filtros import feeds_del_entorno
from railway.iniciar import enlazar


class Servidor(unittest.TestCase):
    def test_feeds_de_la_variable(self):
        self.assertEqual(feeds_del_entorno({"RSS_FEEDS": " https://a.pe/1.xml, https://a.pe/2.xml ,"}),
                         ["https://a.pe/1.xml", "https://a.pe/2.xml"])
        self.assertEqual(feeds_del_entorno({}), [])

    @unittest.skipIf(os.name == "nt", "los enlaces necesitan permisos en Windows")
    def test_el_volume_conserva_los_datos_al_redesplegar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            datos = Path(carpeta) / "volume"
            (datos / "bds").mkdir(parents=True)
            (datos / "bds" / "BD.xlsx").write_text("llenado")
            for version in ("v1", "v2"):   # dos despliegues
                app = Path(carpeta) / version
                (app / "bds").mkdir(parents=True)
                (app / "bds" / "LEEME.txt").write_text(version)
                enlazar(app, datos, ("bds",))
                self.assertEqual((app / "bds" / "BD.xlsx").read_text(), "llenado")
                self.assertEqual((datos / "bds" / "LEEME.txt").read_text(), version)


if __name__ == "__main__":
    unittest.main()
