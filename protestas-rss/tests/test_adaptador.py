import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # donde está comun/

from comun.dominio.alimentar import alimentar  # noqa: E402
from protestas_rss.adaptador import Protestas  # noqa: E402
from protestas_rss.dominio.titulos import palabras  # noqa: E402


def caso(fecha, texto, distrito="Huaraz", lugar="Huaraz", **mas):
    return dict(fecha=fecha, distrito=distrito, lugar=lugar, ente="Docentes", palabras=palabras(texto), **mas)


class AdaptadorTests(unittest.TestCase):
    def setUp(self):
        self.p = Protestas(Path("."), {"hoja": "H"}, sin_internet=True)

    def test_varios_dias_es_un_solo_hecho(self):
        a = caso("2026-12-01", "Docentes UNASAM acatan huelga por homologación y nombramiento")
        b = caso("2026-12-05", "Quinto día: docentes UNASAM continúan huelga por homologación y nombramiento")
        self.assertTrue(self.p.mismo_hecho(a, b))
        self.assertFalse(self.p.mismo_hecho(a, caso("2026-12-20", "Docentes UNASAM huelga homologación nombramiento")))
        self.assertFalse(self.p.mismo_hecho(a, caso("2026-12-01", "Comerciantes ambulantes rechazan desalojo del mercado")))

    def test_poco_texto_avisa_posible_repetida(self):
        auto = Protestas(Path("."), {"hoja": "x"})
        corta = dict(fecha="2026-12-22", ente="Pescadores", tipo="MARCHA", distrito="PENDIENTE", faltan=["modo"],
                     palabras=palabras("Movilizacion de pescadores artesanales"))
        larga = corta | dict(distrito="Huarmey", palabras=palabras("Por culpa de Antamina, pescadores en la calle"))
        self.assertFalse(auto.mismo_hecho(corta, larga))
        for otra, esperado in ((larga, True), (larga | dict(fecha="2026-12-23"), False), (larga | dict(ente="Docentes"), False),
                               (larga | dict(tipo="PLANTÓN"), False), (larga | dict(ente="Ciudadanos"), False)):
            self.assertEqual(esperado, auto.posible_repetida(corta, otra), otra)

    def test_queda_el_primer_dia_y_se_completa_lo_que_faltaba(self):
        base = dict(tipo="PLANTÓN", modo="PACÍFICO", sujeto="CIVILES", duracion="HORAS", manifestantes="MENOS DE 100",
                    humanos="SIN HERIDOS", economicos="SIN AFECTACIÓN ECONÓMICA")
        base.update(motivo="Laboral", ente="Ciudadanos", provincia="Huaraz", distrito="Huaraz", lugar="Calles de Huaraz")
        previo = dict(base, fecha="2026-12-05", faltan=["manifestantes"])
        otra = dict(base, fecha="2026-12-04", manifestantes="100-1000", ente="Docentes", lugar="UGEL de Huaraz", faltan=[])
        self.assertTrue(alimentar(self.p, previo, [("l", "Medio", otra)]))
        self.assertEqual(("Docentes", "UGEL de Huaraz", []), (previo["ente"], previo["lugar"], previo["faltan"]))
        self.assertEqual(("2026-12-04", "100-1000", 150), (previo["fecha"], previo["manifestantes"], previo["puntaje"]))
        self.assertFalse(alimentar(self.p, previo, [("m", "Otro", dict(base, fecha="2026-12-06", tipo="BLOQUEO", faltan=[]))]))
        self.assertEqual("PLANTÓN", previo["tipo"])


if __name__ == "__main__":
    unittest.main()
