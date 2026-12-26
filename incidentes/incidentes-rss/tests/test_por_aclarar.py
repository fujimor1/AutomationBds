import re
import sqlite3
import sys
import unittest
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from incidentes_rss.dominio.incidente import Motivo, Publicacion
from incidentes_rss.infraestructura import decisiones
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO.parents[1]))   # donde está front/


@unittest.skipUnless(find_spec("fastapi") and (find_spec("httpx") or find_spec("httpx2")), "Requiere los extras web")
class PorAclararTests(unittest.TestCase):
    def test_los_tres_botones(self):
        from fastapi.testclient import TestClient

        from front.app import crear_app

        with TemporaryDirectory(dir=PROYECTO) as carpeta:
            ruta, base = Path(carpeta) / "config.toml", Path(carpeta) / "b.sqlite3"
            texto = (PROYECTO / "config/automatizacion.toml").read_text(encoding="utf-8")
            texto = (texto.replace("../data/incidentes.sqlite3", base.name)
                     .replace("../../../bds/BD_Incidentes.xlsx", "p.xlsx")
                     .replace("consultar_ign = true", "consultar_ign = false"))
            for nombre in ("ubigeo.csv", "referencias.csv"):
                texto = texto.replace(f"../data/{nombre}", (PROYECTO / "data" / nombre).as_posix())
            ruta.write_text(texto, encoding="utf-8")
            candidato = {"decision": "revisar", "motivo": Motivo.ACCIDENTE, "titulo": "Choque en prueba"}
            enlaces = [f"https://prueba.example/{n}" for n in ("nuevo", "mismo", "no")]
            with closing(sqlite3.connect(base)) as db:
                repo = RepositorioSQLite(db)
                repo.recibir([Publicacion(e, "Choque", "Texto", "2026-11-28T10:00:00", "x") for e in enlaces])
                for enlace in enlaces:
                    repo.finalizar(enlace, "revision", "Cobertura sin confirmar", candidato)
            with TestClient(crear_app(ruta), base_url="http://127.0.0.1", client=("127.0.0.1", 5000)) as cliente:
                pagina = cliente.get("/?estado=por_aclarar").text
                self.assertIn("No es accidente vehicular", pagina)
                token = re.search(r'name="csrf" value="([0-9a-f]+)"', pagina)[1]
                datos = {"csrf": token, "revisor": "Ana"}

                def enviar(enlace, accion, **extra):
                    return cliente.post("/por-aclarar", data={**datos, "enlace": enlace, "accion": accion, **extra},
                                        follow_redirects=False).status_code

                self.assertEqual(303, enviar(enlaces[0], "registrar"))
                self.assertEqual(422, enviar(enlaces[1], "ya_registrada"))
                with closing(sqlite3.connect(base)) as db:
                    incidente = db.execute("select id from incidentes").fetchone()[0]
                self.assertEqual(303, enviar(enlaces[1], "ya_registrada", incidente=incidente))
                self.assertEqual(303, enviar(enlaces[2], "no_es_accidente"))
                self.assertEqual(422, enviar(enlaces[2], "no_es_accidente"))
                self.assertEqual(403, cliente.post("/por-aclarar", data={"enlace": enlaces[0]}).status_code)
            with closing(sqlite3.connect(base)) as db:
                estados = dict(db.execute("select enlace,estado from publicaciones"))
            self.assertEqual(["vinculado", "vinculado", "descartado"], [estados[e] for e in enlaces])
            self.assertEqual(3, len(decisiones.leer(base)))
