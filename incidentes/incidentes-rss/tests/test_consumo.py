import sqlite3
import unittest
from contextlib import closing
from datetime import date
from unittest.mock import Mock, patch

from incidentes_rss import __main__ as programa
from incidentes_rss.aplicacion.ejecutar_ciclo import ejecutar_ciclo
from incidentes_rss.aplicacion.puertos import ErrorTemporal, RespuestaInvalida
from incidentes_rss.dominio.incidente import Incidente, Motivo, Publicacion, Ubicacion
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite

PUBLICACION = Publicacion("https://medio.example/nota", "Choque en la vía",
                          "Un camión chocó en Huarmey.", "2026-11-28", "Prueba")


class ConsumoTest(unittest.TestCase):
    def ciclo(self, error):
        repo, procesar = Mock(), Mock()
        repo.pendientes.return_value = [(PUBLICACION, 0)]
        procesar.ejecutar.side_effect = error
        with self.assertLogs("incidentes_rss", "WARNING"):
            ejecutar_ciclo(repo, procesar, ())
        return repo

    def test_respuesta_rechazada_pasa_a_revision_sin_reintentos(self):
        repo = self.ciclo(RespuestaInvalida("cita ausente"))
        self.assertEqual(repo.finalizar.call_args.args[1], "revision")
        repo.aplazar.assert_not_called()

    def test_caida_del_servicio_se_reintenta(self):
        repo = self.ciclo(ErrorTemporal("caído"))
        repo.aplazar.assert_called_once()
        repo.finalizar.assert_not_called()

    def buscar_coordenadas(self, latitud):
        estado = {}
        fila = {"id": "caso", "latitud": latitud}
        repo, geo = Mock(), Mock()
        repo.sin_exportar.return_value = [fila]
        repo.estado.side_effect = estado.get
        repo.guardar_estado.side_effect = estado.__setitem__
        geo.buscar.return_value = None
        geo.version = "1"
        incidente = Incidente("caso", Motivo.ACCIDENTE, date(2026, 11, 28),
                              Ubicacion("02", "Ancash", "", ""), "Choque", "enlace",
                              {"precision_coordenadas": "referencia"}, False)

        def vueltas():
            for _ in range(10):
                programa.completar_coordenadas_pendientes(repo, geo)
            return geo.buscar.call_count

        with patch.object(programa, "como_incidente", return_value=incidente):
            primeras = vueltas()
            incidente.detalles["lugar"] = "Puente nuevo"
            return primeras, vueltas()

    def test_sin_punto_busca_tres_veces_y_de_nuevo_con_datos_nuevos(self):
        self.assertEqual(self.buscar_coordenadas(None), (3, 6))

    def test_con_punto_aproximado_busca_una_vez_por_cada_dato_nuevo(self):
        self.assertEqual(self.buscar_coordenadas(-9.5), (1, 2))

    def test_ignora_cambios_menores_del_rss(self):
        with closing(sqlite3.connect(":memory:")) as db:
            repo = RepositorioSQLite(db, hoy=date(2026, 11, 28))
            repo.recibir([PUBLICACION])
            repo.finalizar(PUBLICACION.enlace, "descartado", "", {})
            repo.recibir([Publicacion(PUBLICACION.enlace, "CHOQUE en la via!",
                                      "Un camión  chocó en Huarmey", "2026-11-28", "Prueba")])
            self.assertEqual(repo.pendientes(), [])
            repo.recibir([Publicacion(PUBLICACION.enlace, PUBLICACION.titulo,
                                      "Un camión chocó en Casma.", "2026-11-28", "Prueba")])
            self.assertEqual(len(repo.pendientes()), 1)


if __name__ == "__main__":
    unittest.main()
