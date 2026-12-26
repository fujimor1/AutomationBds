import re
import shutil
import sqlite3
import sys
import unittest
from contextlib import closing
from datetime import date
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from incidentes_rss.dominio.incidente import Incidente, Motivo, Publicacion, Ubicacion
from incidentes_rss.infraestructura.exportador_excel import ExportadorExcel
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO.parents[1]))   # donde está front/
MUESTRA = PROYECTO / "BD_Incidentes_pruebas.xlsx"


@unittest.skipUnless(MUESTRA.exists() and find_spec("fastapi")
                     and (find_spec("httpx") or find_spec("httpx2")), "Requiere el Excel de muestra y los extras web")
class LlenadoTests(unittest.TestCase):
    def test_solo_escribe_tras_confirmar(self):
        from fastapi.testclient import TestClient

        from front.app import crear_app

        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            ruta, base, excel = (Path(carpeta) / n for n in ("config.toml", "b.sqlite3", "p.xlsx"))
            shutil.copy2(MUESTRA, excel)
            texto = (PROYECTO / "config/automatizacion.toml").read_text(encoding="utf-8")
            texto = (texto.replace("../data/incidentes.sqlite3", base.name)
                     .replace("../../../bds/BD_Incidentes.xlsx", excel.name))
            for nombre in ("ubigeo.csv", "referencias.csv"):
                texto = texto.replace(f"../data/{nombre}", (PROYECTO / "data" / nombre).as_posix())
            ruta.write_text(texto, encoding="utf-8")
            incidente = Incidente("llenar-uno", Motivo.ACCIDENTE, date(2026, 11, 27),
                                  Ubicacion("02", "Áncash"), "Choque de prueba", "https://prueba.example/x", {})
            with closing(sqlite3.connect(base)) as db:
                repo = RepositorioSQLite(db)
                repo.recibir([Publicacion(incidente.enlace, "Choque", "Texto", "2026-11-27T10:00:00", "x")])
                repo.registrar_incidente(incidente, {}, None)
                repo.guardar_revision(incidente, None, 0, "aprobado", "Ana", "", {}, [])
            original = excel.read_bytes()
            with TestClient(crear_app(ruta), base_url="http://127.0.0.1", client=("127.0.0.1", 5000)) as cliente:
                inicio = cliente.get("/").text
                self.assertIn("Llenar Excel ahora", inicio)
                self.assertNotIn("Agente", inicio)
                pagina = cliente.get("/llenado").text
                self.assertEqual(original, excel.read_bytes())
                datos = {c: re.search(rf'name="{c}" value="([0-9a-f]+)"', pagina)[1] for c in ("csrf", "huella")}
                datos["revisor"] = "Ana"
                self.assertEqual(422, cliente.post("/llenado", data={**datos, "huella": "0"}).status_code)
                self.assertEqual(303, cliente.post("/llenado", data=datos, follow_redirects=False).status_code)
                self.assertEqual(422, cliente.post("/llenado", data=datos).status_code)
            self.assertIn("llenar-uno", ExportadorExcel(excel, "INCIDENTES", "Tabla1").ids_exportados())
            self.assertEqual(1, len(list((Path(carpeta) / "respaldos_excel").glob("*.xlsx"))))


if __name__ == "__main__":
    unittest.main()
