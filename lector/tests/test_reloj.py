import subprocess
import unittest

from lector import reloj


class Reloj(unittest.TestCase):
    def test_cada_lectura_es_otro_proceso(self):
        pedidos = []
        reloj.leer_en_otro_proceso(lambda orden, **kw: pedidos.append(orden) or subprocess.CompletedProcess(orden, 0))
        self.assertEqual(pedidos[0][-2:], ["lector", "una"])

    def test_una_lectura_fallida_o_colgada_no_detiene_el_reloj(self):
        def colgada(orden, **kw):
            raise subprocess.TimeoutExpired(orden, 1)

        for ejecutar in (colgada, lambda orden, **kw: subprocess.CompletedProcess(orden, 1)):
            with self.assertLogs("lector", "ERROR"):
                reloj.leer_en_otro_proceso(ejecutar)


if __name__ == "__main__":
    unittest.main()
