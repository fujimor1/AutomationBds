"""Si falla una BD, las demás páginas siguen abriendo. Y la página de estado dice qué pasó."""
import re
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from comun.dominio.errores import ErrorDatos
from comun.dominio.publicacion import Publicacion
from fastapi.testclient import TestClient
from front.app import crear_app
from front.features.estado.rutas import veredicto
from front.tests import test_casos


class IndependenciaTests(unittest.TestCase):
    def setUp(self):
        test_casos.CasosTests.setUp(self)
        self.modulos = self.cliente.app.state.modulos

    def abrir(self, ruta):
        cliente = TestClient(crear_app(ruta, self.modulos), base_url="http://127.0.0.1", client=("127.0.0.1", 5000))
        self.addCleanup(cliente.__exit__, None, None, None)
        return cliente.__enter__()

    def comprobar(self, cliente, motivo):
        for direccion in ("/prueba", "/prueba/casos/1", "/prueba/historial", "/prueba/llenado", "/estado"):
            self.assertEqual(200, cliente.get(direccion).status_code, direccion)
        for direccion in ("/", "/historial", "/llenado", "/incidentes/x"):
            r = cliente.get(direccion)
            self.assertEqual(503, r.status_code, direccion)
            self.assertIn("Incidentes no está disponible", r.text)
            self.assertIn('href="/prueba"', r.text)
        self.assertIn(motivo, cliente.get("/estado").text)
        # Y se puede seguir trabajando: corregir un caso guarda y vuelve a su ficha.
        ficha = cliente.get("/prueba/casos/1").text
        fijo = {k: re.search(rf'name="{k}" value="(\w+)"', ficha)[1] for k in ("csrf", "version")}
        r = cliente.post("/prueba/casos/1/campos/tipo", follow_redirects=False,
                         data=fijo | dict(revisor="Ana", motivo="Otro", modo="valor", valor="A"))
        self.assertEqual(303, r.status_code)

    def test_incidentes_mal_configurado(self):
        with self.assertLogs("front.app", "ERROR"):
            self.comprobar(self.abrir(self.dir / "no_existe.toml"), "FileNotFoundError")

    def test_incidentes_no_se_puede_importar(self):
        with patch("front.router.de_incidentes", side_effect=ImportError("falta una librería")), self.assertLogs("front.router", "ERROR"):
            self.comprobar(self.abrir(self.dir / "config.toml"), "falta una librería")

    def test_el_front_arranca_sin_la_carpeta_de_incidentes(self):
        programa = ("import sys; sys.modules['incidentes_rss'] = None\nfrom front.app import app\n"
                    "from fastapi.testclient import TestClient\n"
                    "with TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 1)) as c:\n"
                    "    print(c.get('/').status_code, c.get('/estado').status_code)")
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", programa], capture_output=True, text=True, encoding="utf-8",
                           cwd=Path(__file__).resolve().parents[2])
        self.assertEqual("503 200", r.stdout.strip(), r.stderr[-1500:])

    def test_una_base_danada_no_tumba_a_incidentes(self):
        self.modulos["protestas"] = self.modulos["prueba"]
        self.auto.base.write_bytes(b"esto no es una base" * 100)
        with self.assertLogs("front", "ERROR"):
            self.assertEqual(200, self.cliente.get("/").status_code)
            self.assertEqual(503, self.cliente.get("/prueba").status_code)
            self.assertIn("No disponible", self.cliente.get("/estado").text)

    def test_estado_muestra_el_fallo_y_deja_reintentar(self):
        self.auto._leer_fuentes = lambda cfg: ([], [dict(origen="Paquete X", clase="configuracion", mensaje="clave rechazada")], 1)
        self.auto.consultar()
        for direccion in ("/estado", "/prueba"):
            self.assertRegex(self.cliente.get(direccion).text, "clave rechazada|No se pudo consultar")
        nueva = Publicacion("https://a.pe/9", "Ilegible", "", "2026-12-20T10:00:00-05:00", "Medio")
        with patch.object(self.auto.adaptador, "procesar", side_effect=ErrorDatos("vacía")), self.assertLogs(level="ERROR"):
            self.auto.consultar([nueva])
        pagina = self.cliente.get("/estado").text
        self.assertIn("Ilegible", pagina)
        csrf = re.search(r'name="csrf" value="(\w+)"', pagina)[1]
        self.assertEqual(403, self.cliente.post("/estado/prueba/reintentar", data={"enlace": nueva.enlace}).status_code)
        self.cliente.post("/estado/prueba/reintentar", data={"csrf": csrf, "enlace": nueva.enlace})
        self.assertEqual((0, 1), (self.auto.situacion()["fallidas"], self.auto.situacion()["pendientes"]))

    def test_se_nota_si_la_busqueda_esta_apagada(self):
        ahora = datetime.now(timezone.utc)

        def ver(minutos, estado="completo"):
            return veredicto(dict(espera=5, ultimo=dict(inicio=(ahora - timedelta(minutes=minutos)).isoformat(), estado=estado)), ahora)
        self.assertEqual(("bien", "detenido", "fallido"), (ver(6), ver(30), ver(6, "fallido")))
        self.assertEqual("sin_uso", veredicto(dict(espera=5, ultimo=None), ahora))


if __name__ == "__main__":
    unittest.main()
