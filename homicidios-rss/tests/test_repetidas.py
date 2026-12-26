import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # comun/

from comun.dominio.alimentar import alimentar, contrastes, devolver  # noqa: E402
from homicidios_rss.adaptador import Homicidios  # noqa: E402
from homicidios_rss.dominio.repetidas import mismo_hecho, posible_repetida  # noqa: E402
from homicidios_rss.dominio.victimas import habla_de_varias  # noqa: E402

D = "Desconocido"


class RepetidasTests(unittest.TestCase):
    def test_lo_que_falta_no_es_una_diferencia(self):
        a = dict(fecha="2026-12-20", nombre_com="Luis Paz Soto", sexo="M", edad=30, provincia="Santa", distrito="Chimbote", lugar=D)
        sin_nombre = a | dict(nombre_com=D, edad=D)
        self.assertFalse(mismo_hecho(a, sin_nombre))
        for otro, esperado in ((sin_nombre, True), (a | dict(nombre_com="Luis"), True), (sin_nombre | dict(sexo="F"), False),
                               (a | dict(nombre_com="Juan Ríos"), False), (sin_nombre | dict(distrito="Santa"), False),
                               (sin_nombre | dict(distrito=D, provincia=D), False), (sin_nombre | dict(fecha="2026-12-24"), False)):
            self.assertEqual(esperado, posible_repetida(a, otro), otro)

    def test_otra_fuente_completa_lo_que_falta(self):
        auto = Homicidios(Path("."), {})
        caso = dict(fecha="2026-12-20", nota_fecha="deducida: día de publicación", nombre_com="Luis", nombre="Luis", apellido=D,
                    sexo="M", edad=D, grupo_etario=D, hora=D, horario=D, nacionalidad="Perú", movil="Sicariato", provincia="Santa",
                    distrito=D, lugar=D, latitud=None, longitud=None, precision_coordenadas="")
        otra = caso | dict(fecha="2026-12-19", nota_fecha="deducida: ayer", nombre_com="Luis Paz Soto", apellido="Paz Soto", edad=30,
                           grupo_etario="15 a 34", hora="21:00", horario="Noche", distrito="Chimbote", lugar="Jr. Unión", movil="Robo",
                           latitud=-9.0, longitud=-78.5, precision_coordenadas="lugar")
        original, fuentes = dict(caso), [("l", "Diario", otra)]
        self.assertTrue(alimentar(auto, caso, fuentes, {"hora"}))   # la hora la corrigió una persona
        esperado = otra | dict(hora=D, horario="Noche", movil="Sicariato")
        esperado.update({k: caso[k] for k in ("hora", "horario", "hora_fuente") if k in caso})
        self.assertEqual({k: esperado[k] for k in original}, {k: caso[k] for k in original})
        self.assertEqual(D, caso["hora"])
        self.assertEqual({"movil"}, set(contrastes(auto, caso, fuentes)))
        self.assertFalse(alimentar(auto, caso, fuentes, {"hora"}))   # repetirlo no cambia nada
        devolver(auto, caso, {"l"}, {"hora"})   # no era el mismo hecho
        self.assertEqual(original, {k: caso[k] for k in original})

    def test_no_mezcla_lugares_distintos(self):
        auto = Homicidios(Path("."), {})
        caso = dict(provincia="Santa", distrito=D, lugar=D, latitud=None, longitud=None)
        alimentar(auto, caso, [("l", "x", dict(provincia="Huaraz", distrito="Huaraz", lugar="Jr. A", latitud=-9.5, longitud=-77.5))])
        self.assertEqual((D, D, None), (caso["distrito"], caso["lugar"], caso["latitud"]))

    def test_varias_victimas(self):
        for texto, esperado in (("asesinan a dos hombres en chimbote", True), ("doble homicidio en santa", True), ("dejan tres muertos", True),
                                ("asesinan a un hombre de dos balazos", False)):
            self.assertEqual(esperado, habla_de_varias(texto), texto)


if __name__ == "__main__":
    unittest.main()
