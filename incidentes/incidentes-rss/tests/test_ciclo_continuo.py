import unittest
from pathlib import Path
from unittest.mock import patch

from incidentes_rss import __main__ as programa
from incidentes_rss.infraestructura.configuracion import Configuracion

CONFIG = Path(__file__).resolve().parents[1] / "config/automatizacion.toml"


class Detener(BaseException):
    pass


class CicloContinuoTest(unittest.TestCase):
    def test_descansa_entre_vueltas_y_sigue_despues_de_un_fallo(self):
        pausas = []

        def dormir(segundos):
            pausas.append(segundos)
            if len(pausas) == 3:
                raise Detener

        fallos = [None, RuntimeError("fallo simulado"), None]
        with patch.object(programa, "ejecutar_vuelta", side_effect=fallos) as vuelta, \
                self.assertLogs(programa.LOG, "INFO"), self.assertRaises(Detener):
            programa.ejecutar_continuo(CONFIG, dormir=dormir)
        self.assertEqual(vuelta.call_count, 3)
        self.assertEqual(pausas, [300, 300, 300])

    def test_configuracion_usa_cinco_minutos(self):
        self.assertEqual(Configuracion.cargar(CONFIG).espera_minutos, 5)


if __name__ == "__main__":
    unittest.main()
