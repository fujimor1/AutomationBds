"""Las páginas compartidas, con un módulo de prueba y su propio Excel temporal."""
import re
import sqlite3
import unittest
from contextlib import closing
from datetime import date

import front
from comun.dominio.publicacion import Publicacion
from comun.tests import test_flujo
from fastapi.testclient import TestClient
from front.app import crear_app
from front.modulos import Modulo
from incidentes_rss.dominio.incidente import Incidente, Motivo
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite

import openpyxl


class CasosTests(unittest.TestCase):
    def setUp(self):
        test_flujo.FlujoTests.setUp(self)   # Excel de una fila y su Automatizacion
        a = self.auto.adaptador
        a.campos = [("fecha", "Fecha (AAAA-MM-DD)", None), ("nombre", "Nombre", None), ("tipo", "Tipo", ["A", "B"]),
                    ("distrito", "Distrito", None), ("latitud", "Latitud", None), ("longitud", "Longitud", None)]
        a.obligatorios, a.campo_titulo = {"fecha", "tipo"}, "nombre"
        a.corregir = lambda datos, forma: datos.update(forma)
        dudosa = a.procesar
        a.procesar = lambda p, f: dudosa(p, f) | {"decision": "revisar" if "duda" in p.titulo else "si"}
        self.auto.consultar([Publicacion(f"https://a.pe/{n}", t, "Texto de la noticia", "2026-12-20T10:00:00-05:00", "Medio")
                             for n, t in ((1, "<b>Luis</b>"), (2, "<b>Luis</b>"), (3, "Rosa"), (4, "duda"))])
        # Incidentes con una base temporal: la prueba no toca la real.
        original = front.INCIDENTES / "config" / "automatizacion.toml"
        texto = original.read_text(encoding="utf-8").replace("../data/incidentes.sqlite3", (self.dir / "i.sqlite3").as_posix())
        for archivo in ("data", "../../bds"):
            texto = texto.replace(f'"../{archivo}/', f'"{(front.INCIDENTES / archivo).resolve().as_posix()}/')
        ruta = self.dir / "config.toml"
        ruta.write_text(texto, encoding="utf-8")
        self.base_incidentes = self.dir / "i.sqlite3"
        otras = {"prueba": Modulo("prueba", "Pruebas", "prueba", True, auto=self.auto), "rota": Modulo("rota", "Rota", error="falta algo")}
        cliente = TestClient(crear_app(ruta, otras), base_url="http://127.0.0.1", client=("127.0.0.1", 5000))
        self.cliente = cliente.__enter__()
        self.addCleanup(cliente.__exit__, None, None, None)

    def test_menu_lleva_a_todas(self):
        for direccion in ("/", "/prueba", "/historial"):
            pagina = self.cliente.get(direccion)
            self.assertEqual(200, pagina.status_code, direccion)
            for enlace in ('href="/"', 'href="/prueba"', 'href="/rota"'):
                self.assertIn(enlace, pagina.text)

    def test_modulo_roto_o_desconocido(self):
        rota = self.cliente.get("/rota")
        self.assertEqual(503, rota.status_code)
        self.assertIn("falta algo", rota.text)
        self.assertEqual(404, self.cliente.get("/noexiste").status_code)
        self.assertEqual(404, self.cliente.get("/prueba/casos/99").status_code)

    def enviar(self, direccion, codigo=303, **datos):
        """Envía un formulario de la ficha con el csrf y la versión que muestra."""
        ficha = self.cliente.get(self.ficha).text
        fijo = {k: re.search(rf'name="{k}" value="(\w+)"', ficha)[1] for k in ("csrf", "version") if f'name="{k}"' in ficha}
        r = self.cliente.post(direccion, data=fijo | {"revisor": "Ana"} | datos, follow_redirects=False)
        self.assertEqual(codigo, r.status_code, r.text[-1500:])
        return self.cliente.get(r.headers["location"]).text if codigo == 303 else r.text

    ficha = "/prueba/casos/1"

    def test_misma_estructura_que_incidentes(self):
        """Mismas secciones, pestañas y columnas en la bandeja."""
        def partes(html):
            return (re.findall(r'<(?:section|aside|nav|table)[^>]*class="([^"]*)"', html),
                    re.findall(r'<a href="[^"]*"\s*(?:class="activo" aria-current="page")?>([^<]+)</a>', html),
                    re.findall(r'<span class="metrica-datos"><span>([^<]+)', html))
        uno, otro = self.cliente.get("/?q=nada").text, self.cliente.get("/prueba?q=nada").text
        self.assertEqual(partes(uno), partes(otro))
        columnas = re.findall(r'role="columnheader"[^>]*>([^<]+)', self.cliente.get("/prueba").text)
        self.assertEqual(["Prueba", "Ubicación", "Fecha del hecho", "Última actualización", "Estado de revisión", "Fuentes"], columnas)

    def test_corregir_aprobar_y_llenar(self):
        lista = self.cliente.get("/prueba").text
        self.assertIn("&lt;b&gt;Luis", lista)
        self.assertIn("Último ciclo RSS", lista)
        self.assertNotIn("casos/2", lista)   # la repetida es una fuente del caso 1
        ficha = self.cliente.get(self.ficha).text
        self.assertIn("2 fuentes", ficha)
        self.assertIn("Resuelve 1 campo pendiente", ficha)
        self.enviar(self.ficha + "/decision", 422, accion="aprobar")
        self.assertEqual(403, self.cliente.post(self.ficha + "/decision", data={"csrf": "x"}).status_code)
        cambio = dict(motivo="La noticia no lo decía", modo="valor")
        self.enviar(self.ficha + "/campos/tipo", 422, **cambio, valor="Z")
        self.enviar(self.ficha + "/campos/tipo", 422, **cambio, valor="B", version="7")
        self.enviar(self.ficha + "/campos/tipo", 422, **cambio, valor="B", enlace="https://a.pe/1", evidencia="inventada")
        self.assertIn("En corrección", self.enviar(self.ficha + "/campos/tipo", **cambio, valor="B",
                                                   enlace="https://a.pe/1", evidencia="Texto de la noticia"))
        self.enviar(self.ficha + "/campos/coordenadas", 422, **cambio, latitud="200", longitud="1")
        self.assertIn("-9.500000, -77.500000", self.enviar(self.ficha + "/campos/coordenadas", **cambio,
                                                           latitud="-9,5", longitud="-77.5", fuente_coordenadas="Mapa"))
        # Si cambia el distrito, el punto anterior debe confirmarse antes de aprobar.
        self.enviar(self.ficha + "/campos/distrito", **cambio, valor="Huaraz")
        self.assertIn("coordenadas", self.enviar(self.ficha + "/decision", 422, accion="aprobar"))
        self.enviar(self.ficha + "/campos/coordenadas", **cambio, latitud="-9.6", longitud="-77.5")
        self.enviar(self.ficha + "/campos/nombre", **cambio, valor="Luis Paz")
        self.assertIn("Prueba aprobada", self.enviar(self.ficha + "/decision", accion="aprobar"))
        self.assertIn("Luis Paz", self.cliente.get("/prueba/historial").text)
        llenado = self.cliente.get("/prueba/llenado").text
        datos = {k: re.search(rf'name="{k}" value="(\w+)"', llenado)[1] for k in ("csrf", "huella")}
        self.assertEqual(422, self.cliente.post("/prueba/llenado", data=datos).status_code)
        self.assertIn("Excel llenado", self.cliente.post("/prueba/llenado", data=datos | {"revisor": "Ana"}).text)
        self.assertEqual("Luis Paz", openpyxl.load_workbook(self.dir / "bd.xlsx")["H"]["C3"].value)
        self.assertIn("exportado a Excel", self.cliente.get(self.ficha).text)

    def test_unir_y_separar(self):
        unido = self.enviar(self.ficha + "/unir", destino="3")
        self.assertIn("3 fuentes", unido)
        self.assertEqual("/prueba/casos/3", self.cliente.get(self.ficha, follow_redirects=False).headers["location"])
        self.ficha = "/prueba/casos/3"
        self.assertIn("2 fuentes", self.enviar(self.ficha + "/separar", fuente="1"))
        self.assertIn("casos/1", self.cliente.get("/prueba").text)

    def test_posible_repetida(self):
        self.auto.adaptador.posible_repetida = lambda a, b: {a["nombre"], b["nombre"]} == {"<b>Luis</b>", "Rosa"}
        self.assertIn("Posible repetida del caso #3", self.cliente.get("/prueba").text)
        self.enviar(self.ficha + "/campos/tipo", motivo="x", modo="valor", valor="B")
        self.assertIn("confirma si es repetida", self.enviar(self.ficha + "/decision", 422, accion="aprobar"))
        self.enviar(self.ficha + "/repetida", 422, otro="3", accion="misma", revisor="")
        self.enviar(self.ficha + "/repetida", 422, otro="4", accion="misma")
        # "Es otra" se recuerda en los dos casos y deja aprobar.
        self.assertNotIn("Posible repetida", self.enviar(self.ficha + "/repetida", otro="3", accion="otra"))
        self.assertNotIn("Posible repetida", self.cliente.get("/prueba/casos/3").text)
        self.assertIn("Prueba aprobada", self.enviar(self.ficha + "/decision", accion="aprobar"))

    def test_es_la_misma_conserva_la_que_tiene_mas_datos(self):
        self.auto.adaptador.posible_repetida = lambda a, b: {a["nombre"], b["nombre"]} == {"<b>Luis</b>", "Rosa"}
        self.enviar("/prueba/casos/3/campos/tipo", motivo="x", modo="valor", valor="B")
        r = self.enviar(self.ficha + "/repetida", otro="3", accion="misma")
        self.assertIn("Revisar prueba", r)
        self.assertIn("3 fuentes", r)
        self.assertEqual("/prueba/casos/3", self.cliente.get(self.ficha, follow_redirects=False).headers["location"])

    def incidentes(self):
        with closing(sqlite3.connect(self.base_incidentes)) as db:
            return {i: (estado, motivo, titulo, enlace) for i, estado, motivo, titulo, enlace in
                    db.execute("select id,estado_revision,motivo,titulo,enlace from incidentes where id like 'homicidios-%'")}

    def test_lo_aprobado_pasa_a_incidentes(self):
        """Una fila por víctima, se retira si se corrige y pregunta si parece ya escrito en el Excel."""
        a = self.auto.adaptador
        a.otra_victima = lambda d: d | {"nombre": "Otra"}
        a.para_incidentes = lambda d, titulo: dict(titulo=d["nombre"], persona=d["nombre"])
        app = self.cliente.app
        app.state.modulos["homicidios"] = Modulo("homicidios", "Homicidios", "homicidio", auto=self.auto)
        with self.auto.almacen() as almacen:
            for c in almacen.lista():
                almacen.guardar_datos(c["id"], c["datos"] | dict(tipo="B", provincia="Santa", distrito="Chimbote"))
        self.ficha = "/homicidios/casos/3"
        self.assertEqual({}, self.incidentes())
        self.assertIn("También está en Incidentes", self.enviar(self.ficha + "/decision", accion="aprobar"))
        nueva = self.enviar(self.ficha + "/victima")
        self.assertIn("Completa los datos de esta víctima", nueva)
        self.ficha = "/homicidios/casos/5"
        self.enviar(self.ficha + "/campos/nombre", motivo="x", modo="valor", valor="Ana Ríos")
        self.enviar(self.ficha + "/decision", accion="aprobar")
        self.assertEqual({"homicidios-3": ("aprobado", "HOMICIDIO", "Rosa", "https://a.pe/3"),
                          "homicidios-5": ("aprobado", "HOMICIDIO", "Ana Ríos", "https://a.pe/3")}, self.incidentes())
        bandeja = self.cliente.get("/?motivo=HOMICIDIO").text
        self.assertIn("Se revisa en Homicidios", bandeja)
        self.assertNotIn("Ana Ríos", self.cliente.get("/?motivo=PROTESTA").text)
        self.assertEqual("/homicidios/casos/5", self.cliente.get("/incidentes/homicidios-5", follow_redirects=False).headers["location"])
        self.assertIn("Ana Ríos", self.cliente.get("/llenado").text)
        # Al corregirlo en su BD sale de lo que se exporta hasta que se apruebe otra vez.
        self.enviar(self.ficha + "/campos/nombre", motivo="x", modo="valor", valor="Ana Soto")
        self.assertEqual("requiere_correccion", self.incidentes()["homicidios-5"][0])
        self.assertNotIn("Ana", self.cliente.get("/llenado").text)
        self.enviar(self.ficha + "/decision", accion="aprobar")
        self.assertEqual(("aprobado", "Ana Soto"), self.incidentes()["homicidios-5"][::2])
        # El Excel de homicidios recibe las dos filas con el enlace limpio.
        llenado = self.cliente.get("/homicidios/llenado").text
        datos = {k: re.search(rf'name="{k}" value="(\w+)"', llenado)[1] for k in ("csrf", "huella")}
        self.cliente.post("/homicidios/llenado", data=datos | {"revisor": "Ana"})
        hoja = openpyxl.load_workbook(self.dir / "bd.xlsx")["H"]
        self.assertEqual([("Rosa", "https://a.pe/3"), ("Ana Soto", "https://a.pe/3")],
                         [(hoja.cell(f, 3).value, hoja.cell(f, 4).value) for f in (3, 4)])

    def test_pregunta_si_ya_estaba_en_el_excel_de_incidentes(self):
        app = self.cliente.app
        app.state.modulos["homicidios"] = Modulo("homicidios", "Homicidios", "homicidio", auto=self.auto)
        with closing(sqlite3.connect(self.base_incidentes)) as db:
            RepositorioSQLite(db).importar_historico([Incidente(
                "historico-1", Motivo.HOMICIDIO, date(2026, 12, 20), app.state.catalogo.resolver("Áncash", "Santa", "Chimbote"),
                "Hombre asesinado en Chimbote", "https://b.pe/9", {})])
        with self.auto.almacen() as almacen:
            for c in almacen.lista():
                almacen.guardar_datos(c["id"], c["datos"] | dict(tipo="B", provincia="Santa", distrito="Chimbote"))
        for id_, accion, estado in ((1, "misma", "descartado"), (3, "otra", "aprobado")):
            self.ficha = f"/homicidios/casos/{id_}"
            self.assertIn("Puede que ya esté", self.enviar(self.ficha + "/decision", accion="aprobar"))
            self.assertEqual("requiere_correccion", self.incidentes()[f"homicidios-{id_}"][0])
            self.assertNotIn("Puede que ya esté", self.enviar(self.ficha + "/incidentes", accion=accion))
            self.assertEqual(estado, self.incidentes()[f"homicidios-{id_}"][0])

    def test_por_aclarar_y_descartar(self):
        self.assertNotIn("casos/4", self.cliente.get("/prueba").text)
        self.assertIn("duda", self.cliente.get("/prueba?estado=por_aclarar").text)
        self.enviar("/prueba/por-aclarar", 422, accion="ya_registrada", caso="4", incidente="")
        self.enviar("/prueba/por-aclarar", accion="registrar", caso="4")
        self.assertIn("casos/4", self.cliente.get("/prueba?estado=pendiente").text)
        self.enviar("/prueba/por-aclarar", 422, accion="no_es", caso="4")
        self.enviar(self.ficha + "/decision", 422, accion="descartar")
        self.assertIn("fue descartada", self.enviar(self.ficha + "/decision", accion="descartar", motivo="No es"))
        self.assertNotIn("casos/1", self.cliente.get("/prueba").text)

    def test_la_automatizacion_no_pisa_a_la_persona(self):
        a, antes = self.auto.adaptador, self.auto.adaptador.procesar
        a.bloques = {"tipo": ("tipo",)}
        a.procesar = lambda p, f: (h := antes(p, f)) | {"datos": h["datos"] | {"tipo": "A"}}
        repetida = lambda n: [Publicacion(f"https://a.pe/{n}", "Rosa", "", "2026-12-20T10:00:00-05:00", "Radio X")]
        self.ficha = "/prueba/casos/3"
        self.auto.consultar(repetida(8))
        ficha = self.cliente.get(self.ficha).text
        self.assertIn("Datos actualizados", ficha)
        self.assertIn("Tomado de Radio X", ficha)
        self.enviar(self.ficha + "/campos/tipo", motivo="x", modo="valor", valor="B")
        self.auto.consultar(repetida(9))
        with self.auto.almacen() as a:
            self.assertEqual("B", a.uno(3)["datos"]["tipo"])


if __name__ == "__main__":
    unittest.main()
