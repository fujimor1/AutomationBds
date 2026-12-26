import datetime as dt
import unittest

from protestas_rss.dominio import criterios
from protestas_rss.dominio.fechas import fecha_hecho
from protestas_rss.dominio.reglas import decidir


class ReglasTests(unittest.TestCase):
    def test_un_anuncio_no_cuenta(self):
        for t in ("Convocan a paro provincial para el martes 29 de diciembre", "Sutep Áncash anuncia posible huelga nacional indefinida",
                  "HUARMEY ACATARÁ PARO PROVINCIAL DE 48 HORAS"):
            self.assertEqual("anuncio", decidir(.95, t), t)

    def test_la_que_ya_se_da_si(self):
        for t in ("Trabajadores realizan plantón frente a la municipalidad", "Transportistas bloquean la Panamericana Norte",
                  "Docentes acatan paro y anuncian nueva marcha para el lunes"):
            self.assertEqual("protesta", decidir(.95, t), t)

    def test_palabras_con_otro_sentido(self):
        for t in ("Huaico bloquea la carretera Casma - Huaraz", "Ponen en marcha obra de agua", "Falleció de un paro cardíaco"):
            self.assertEqual("no", decidir(.05, t), t)

    def test_sin_dato_va_el_valor_mas_bajo(self):
        c, faltan = criterios.leer("Pobladores protestan por falta de agua")
        self.assertEqual(("PLANTÓN", "PACÍFICO", "MENOS DE 100", "HORAS"), (c["tipo"], c["modo"], c["manifestantes"], c["duracion"]))
        self.assertIn("manifestantes", faltan)
        self.assertNotIn("tipo", faltan)
        self.assertEqual(110, criterios.puntaje(c))

    def test_criterios_que_si_dice(self):
        c, _ = criterios.leer("Sindicato de construcción civil bloquea la vía en paro de 48 horas; participan 911 trabajadores")
        self.assertEqual(("BLOQUEO", "ONGS, SINDICATOS", "DÍAS", "100-1000"),
                         (c["tipo"], c["sujeto"], c["duracion"], c["manifestantes"]))

    def test_una_muerte_anterior_no_es_de_la_protesta(self):
        c, _ = criterios.leer("Familiares marchan y exigen justicia por la muerte de una joven")
        self.assertEqual("SIN HERIDOS", c["humanos"])

    def test_cortes_de_la_formula(self):
        self.assertEqual(["Impacto bajo", "Impacto medio", "Impacto medio", "Impacto Alto"],
                         [criterios.impacto(p) for p in (310, 320, 550, 560)])

    def test_fecha(self):
        jueves = dt.datetime(2026, 12, 24, 9)
        self.assertEqual("2026-12-23", fecha_hecho("Ayer protestaron", jueves).isoformat())
        self.assertEqual("2026-12-22", fecha_hecho("Este martes marcharon", jueves).isoformat())
        self.assertEqual("2026-12-24", fecha_hecho("Vecinos del A.H. 20 de diciembre protestan", jueves).isoformat())


if __name__ == "__main__":
    unittest.main()
