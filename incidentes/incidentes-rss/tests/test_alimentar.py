import json
import sqlite3
import unittest
from datetime import date

from incidentes_rss.aplicacion.alimentar_incidente import AlimentarIncidente
from incidentes_rss.aplicacion.puertos import Coordenadas
from incidentes_rss.dominio.incidente import Incidente, Motivo, Publicacion, Ubicacion
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite

CASMA, COMANDANTE = Ubicacion("0205", "Áncash", "Casma"), Ubicacion("020503", "Áncash", "Casma", "Comandante Noel")


class Catalogo:
    def resolver(self, departamento, provincia, distrito):
        return {"": Ubicacion("02", "Áncash"), "Casma": COMANDANTE if distrito else CASMA}.get(
            provincia, Ubicacion("0201", "Áncash", provincia))


class Geo:
    def buscar(self, ubicacion, pistas):
        return Coordenadas(-9.4, -78.3, "Mapa", "referencia")


class AlimentarTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.repo = RepositorioSQLite(self.db)
        self.repo.recibir([Publicacion(e, "Choque", "Texto", "2026-12-22", "Medio") for e in "abc"])
        self.repo.registrar_incidente(Incidente("i", Motivo.ACCIDENTE, date(2026, 12, 23), CASMA, "Choque", "a",
                                                {"lugar": "sector Tabón", "fecha_asumida": "1"}), {}, None)
        self.servicio = AlimentarIncidente(self.repo, Catalogo(), Geo())

    def vincular(self, enlace, **candidato):
        self.db.execute("UPDATE publicaciones SET incidente_id='i', candidato=json(?) WHERE enlace=?",
                        (json.dumps(candidato), enlace))

    def test_completa_y_no_reemplaza(self):
        self.vincular("b", provincia="Casma", distrito="Comandante Noel", lugar="puente Grau", ruta_km="km 387", fecha_hecho="2026-12-22")
        self.assertTrue(self.servicio.ejecutar("i"))
        caso = self.repo.caso_revision("i")
        i = caso["incidente"]
        self.assertEqual(("Comandante Noel", "sector Tabón", "km 387", date(2026, 12, 22), -9.4),
                         (i.ubicacion.distrito, i.detalles["lugar"], i.detalles["ruta_km"], i.fecha, caso["coordenadas"].latitud))
        eventos = [e["evento"] for e in caso["actividad"]]
        self.assertIn("Datos actualizados", eventos)
        self.assertIn("Dato distinto en otra fuente", eventos)
        self.assertFalse(self.servicio.ejecutar("i"))
        self.assertEqual(len(eventos), len(self.repo.caso_revision("i")["actividad"]))

    def test_respeta_a_la_persona_lo_aprobado_y_otra_provincia(self):
        self.vincular("b", provincia="Huaraz", ruta_km="km 200")
        self.assertFalse(self.servicio.ejecutar("i"))
        self.vincular("b", provincia="Casma", ruta_km="km 387")
        self.db.execute("""INSERT INTO historial_revision(incidente_id,version,fecha,revisor,estado,motivo,cambios)
                           VALUES ('i',1,'2026-12-23','Ana','requiere_correccion','','{"ruta_km": {}}')""")
        self.assertFalse(self.servicio.ejecutar("i"))
        self.db.execute("DELETE FROM historial_revision")
        self.db.execute("UPDATE incidentes SET estado_revision='aprobado'")
        self.assertFalse(self.servicio.ejecutar("i"))


if __name__ == "__main__":
    unittest.main()
