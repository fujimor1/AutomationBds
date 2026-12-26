"""Qué pasa cuando algo falla: el RSS, una noticia, la configuración o un corte a mitad de camino."""
import io
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import openpyxl

from comun.dominio.errores import ErrorConfiguracion, ErrorDatos, ErrorTemporal, ExcelOcupado
from comun.dominio.publicacion import Publicacion
from comun.infraestructura import fuentes, http
from comun.infraestructura.cerrojo import cerrojo
from comun.tests import test_flujo

ABRIR = "urllib.request.urlopen"


def codigo(n):
    return urllib.error.HTTPError("https://x.pe", n, "", {}, None)


class PeticionTests(unittest.TestCase):
    def leer(self, *respuestas):
        self.pausas = []
        with patch(ABRIR, side_effect=respuestas) as self.abrir:
            return http.leer("https://x.pe", dormir=self.pausas.append)

    def test_lo_temporal_se_reintenta(self):
        self.assertEqual(b"ok", self.leer(codigo(503), urllib.error.URLError(TimeoutError()), io.BytesIO(b"ok")))
        self.assertEqual([1, 2], self.pausas)
        with self.assertRaises(ErrorTemporal):
            self.leer(*[TimeoutError()] * 3)

    def test_una_clave_mala_no_se_reintenta(self):
        for n, tipo in ((401, ErrorConfiguracion), (404, ErrorConfiguracion), (400, ErrorDatos)):
            with self.assertRaises(tipo):
                self.leer(codigo(n))
            self.assertEqual(1, self.abrir.call_count)


class FuentesTests(unittest.TestCase):
    def test_una_fuente_mala_no_detiene_a_las_demas(self):
        rss = b"<rss><channel><item><title>T</title><link>https://a.pe/1</link></item></channel></rss>"
        with patch(ABRIR, side_effect=[codigo(401), io.BytesIO(rss)]), patch.dict("os.environ", clear=True):
            noticias, fallos, total = fuentes.leer({"rss": {"feeds": ["https://x.pe/secreto1", "https://x.pe/b"], "bundles": ["P"]}})
        self.assertEqual((["https://a.pe/1"], 3), ([p.enlace for p in noticias], total))
        self.assertEqual(["configuracion"] * 2, [f["clase"] for f in fallos])
        self.assertIn("RSS_API_KEY", fallos[1]["mensaje"])
        self.assertNotIn("secreto1", str(fallos))   # la dirección del feed es privada

    def test_sin_fuentes_o_con_basura(self):
        self.assertEqual("configuracion", fuentes.leer({})[1][0]["clase"])
        with patch(ABRIR, return_value=io.BytesIO(b"no es xml")):
            self.assertEqual("datos", fuentes.leer({"rss": {"feeds": ["https://x.pe/a"]}})[1][0]["clase"])


class ConsultaTests(unittest.TestCase):
    def setUp(self):
        test_flujo.FlujoTests.setUp(self)
        self.noticia = Publicacion("https://a.pe/1", "Luis", "", "2026-12-20T10:00:00-05:00", "x")

    def fuentes(self, publicaciones=(), fallos=0, total=1):
        malas = [dict(origen="Feed", clase="temporal", mensaje="caído")] * fallos
        self.auto._leer_fuentes = lambda cfg: (list(publicaciones), malas, total)

    def ya(self):
        """Como si hubiera pasado la espera."""
        with self.auto.almacen() as a:
            a.db.execute("update publicaciones set reintentar_desde=0")
            a.db.commit()

    def casos(self):
        return sum(self.auto.resumen().values())

    def test_un_rss_caido_no_es_una_consulta_completa(self):
        self.fuentes([self.noticia])
        self.auto.consultar()
        bien = self.auto.situacion()
        self.assertEqual("completo", bien["ultimo"]["estado"])
        self.fuentes(fallos=1)
        self.auto.consultar()
        mal = self.auto.situacion()
        self.assertEqual(("fallido", "caído"), (mal["ultimo"]["estado"], mal["ultimo"]["fallos"][0]["mensaje"]))
        self.assertEqual(bien["ultimo"]["inicio"], mal["correcto"])
        self.fuentes(fallos=1, total=2)
        self.auto.consultar()
        self.assertEqual("incompleto", self.auto.situacion()["ultimo"]["estado"])

    def test_la_noticia_que_falla_se_guarda_y_se_reintenta(self):
        with patch.object(self.auto.adaptador, "procesar", side_effect=RuntimeError("roto")), self.assertLogs(level="ERROR"):
            self.assertEqual(1, self.auto.consultar([self.noticia])["errores"])
        s = self.auto.situacion()
        self.assertEqual(("incompleto", 1, "inesperado"), (s["ultimo"]["estado"], s["pendientes"], s["con_fallo"][0]["clase"]))
        self.auto.consultar([])   # aún no le toca
        self.assertEqual(0, self.casos())
        self.ya()
        self.assertEqual(1, self.auto.consultar([])["nuevas"])   # aunque ya no esté en el feed
        self.assertEqual((0, []), (self.auto.situacion()["pendientes"], self.auto.situacion()["con_fallo"]))

    def test_una_mala_no_detiene_a_las_demas(self):
        original = self.auto.adaptador.procesar

        def procesar(p, fecha):
            if p.titulo == "Mala":
                raise ErrorDatos("ilegible")
            return original(p, fecha)
        mala = Publicacion("https://a.pe/0", "Mala", "", self.noticia.fecha, "x")
        with patch.object(self.auto.adaptador, "procesar", procesar), self.assertLogs(level="ERROR"):
            r = self.auto.consultar([mala, self.noticia])
        self.assertEqual((1, 1, 1), (r["nuevas"], r["errores"], self.auto.situacion()["fallidas"]))   # lo ilegible no se repite

    def test_tras_ocho_intentos_decide_una_persona(self):
        with patch.object(self.auto.adaptador, "procesar", side_effect=ErrorTemporal("caído")), self.assertLogs(level="ERROR"):
            self.auto.consultar([self.noticia])
            for _ in range(7):
                self.assertEqual(0, self.auto.situacion()["fallidas"])
                self.ya()
                self.auto.consultar([])
        self.assertEqual((1, 0), (self.auto.situacion()["fallidas"], self.auto.situacion()["pendientes"]))
        self.assertEqual(1, self.auto.reintentar())
        self.assertEqual(1, self.auto.consultar([])["nuevas"])

    def test_si_falta_el_modelo_lo_recibido_espera(self):
        with patch.object(self.auto.adaptador, "preparar", side_effect=ValueError("Falta el modelo")):
            with self.assertRaises(ErrorConfiguracion):
                self.auto.consultar([self.noticia])
        s = self.auto.situacion()
        self.assertEqual(("fallido", 1), (s["ultimo"]["estado"], s["pendientes"]))
        self.assertIn("Falta el modelo", s["ultimo"]["fallos"][0]["mensaje"])
        self.assertEqual(1, self.auto.consultar([])["nuevas"])

    def test_las_descartadas_no_se_repiten_salvo_que_se_pida(self):
        with patch.object(self.auto.adaptador, "procesar", return_value="no_es") as procesar:
            self.assertEqual(1, self.auto.consultar([self.noticia])["no_es"])
            self.auto.consultar([self.noticia])
            self.assertEqual(1, procesar.call_count)
        self.assertEqual(1, self.auto.reintentar("descartada"))
        self.assertEqual(1, self.auto.consultar([])["nuevas"])

    def test_un_corte_tras_crear_el_caso_no_lo_duplica(self):
        self.auto.consultar([self.noticia])
        with self.auto.almacen() as a:
            a.db.execute("update publicaciones set estado='pendiente'")
            a.db.commit()
        self.auto.consultar([])
        self.assertEqual((1, 0), (self.casos(), self.auto.situacion()["pendientes"]))

    def test_un_corte_tras_escribir_el_excel_no_duplica_filas(self):
        self.auto.consultar([self.noticia])
        self.auto.guardar(1, {}, "aprobado")
        escribir = self.auto._escribir

        def y_se_corta(*datos):
            escribir(*datos)
            raise OSError("corte de luz")
        self.auto._escribir = y_se_corta
        with self.assertRaises(OSError):
            self.auto.llenar(self.auto.pendientes()[1], "Ana")
        self.auto._escribir = escribir
        self.auto.llenar(self.auto.pendientes()[1], "Ana")
        self.assertEqual("A1:D3", openpyxl.load_workbook(self.dir / "bd.xlsx")["H"].tables["T"].ref)
        self.assertEqual(1, self.auto.resumen()["exportado"])

    def test_una_base_de_antes_se_actualiza_sola(self):
        import sqlite3
        self.auto.base.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.auto.base)
        db.execute("create table ciclos(id integer primary key autoincrement, inicio text, estado text)")
        db.execute("insert into ciclos(inicio,estado) values('2026-12-25T00:00:00+00:00','completo')")
        db.commit()
        db.close()
        self.assertEqual([], self.auto.situacion()["ultimo"]["fallos"])


class CerrojoTests(unittest.TestCase):
    def test_se_suelta_si_el_proceso_muere(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "x.llenando"
            programa = ("import sys; from pathlib import Path; from comun.infraestructura.cerrojo import cerrojo\n"
                        "with cerrojo(Path(sys.argv[1]), OSError()): print('listo', flush=True); sys.stdin.read()")
            otro = subprocess.Popen([sys.executable, "-c", programa, str(ruta)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    cwd=Path(__file__).resolve().parents[2])
            try:
                self.assertEqual(b"listo", otro.stdout.readline().strip())
                with self.assertRaises(ExcelOcupado), cerrojo(ruta, ExcelOcupado()):
                    pass
            finally:
                otro.kill()
                otro.communicate()
            with cerrojo(ruta, ExcelOcupado()):
                pass


if __name__ == "__main__":
    unittest.main()
